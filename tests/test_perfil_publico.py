"""Hunter's public profile (tooling/perfil_publico.py and perfil_publico_ui.py through the real app).

Intent sources: the maker's request that the personal profile ends up public, and the approved plan of that work. Every
sentence passes claims.check(strict) against the confirmed notes plus the master CV, and a flagged one is dropped and
counted; no sentence carries salary, email, phone or a person named after a cue word such as «jefa Marta»; without a model the sections are the
person's notes as written; approving records the time and hash of the exact text and any later change to the text or
the memory voids it; only an approved text leaves (copy, web page, Markdown). Transports are stand-ins and the Keychain
is the suite's stub; every note, CV and contact value is synthetic.
"""
import hashlib
import html
import json
import os
import re
from pathlib import Path

import pytest

from tooling import interview_coach as coach, memoria, perfil_publico as pub, prefill, providers, second_reader as sr, survey
from tests.support_providers import KEY

TODAY = "2026-12-15"
CV = """# Ana Prueba

Analista de datos · Monterrey · ana@ejemplo.test · 5512345678

## Experiencia
- Dirigí un equipo de 5 analistas en Banco Azul entre 2018 y 2022.
- Construí tableros de ventas con SQL y Python.
"""
NOTES = {
    "public": "Soy analista de datos con gusto por explicar. Me importa que los números se entiendan.",
    "do": "Quiero construir tableros de ventas con SQL y Python.",
    "strengths": "Explicar datos con claridad\nConstruir tableros de ventas",
    "learn": "Quiero aprender Rust",
    "salary": "45 mil al mes",
}
MODEL = {"titular": "Soy analista de datos con gusto por explicar.",
         "acerca": ["Me importa que los números se entiendan."],
         "busco": ["Quiero construir tableros de ventas con SQL y Python."],
         "fortalezas": ["Explicar datos con claridad"], "aprender": ["Quiero aprender Rust"]}


@pytest.fixture(autouse=True)
def private(tmp_path, monkeypatch):
    monkeypatch.setattr(survey, "PATH", str(tmp_path / "private" / "encuesta.json"))
    monkeypatch.setattr(memoria, "PATH", str(tmp_path / "private" / "memoria" / "perfil.json"))
    cv = tmp_path / "cv"
    cv.mkdir()
    (cv / "maestro.md").write_text(CV, encoding="utf-8")
    monkeypatch.setattr(pub.documents, "CV_ROOT", cv)
    mine = tmp_path / "postular.yaml"
    mine.write_text("first_name: Ana\nlast_name: Prueba\ncity: Monterrey\nemail: ana@ejemplo.test\nphone: 5512345678\n", encoding="utf-8")
    monkeypatch.setattr(prefill, "DATA_PATH", mine)


def note(topic, text, step="text"):
    mid = memoria.add_message(topic, step, text, TODAY)
    memoria.confirm(memoria.load(), topic, mid)


def add_note(topic, text):
    """A second note on a topic that already has one, as Hunter's proposal confirmed by the person does."""
    memoria.add_message(topic, "text", text, TODAY)
    memoria.confirm_proposed(memoria.load(), topic, text, text)


def remember(**over):
    for topic, text in {**NOTES, **over}.items():
        if text:
            note(topic, text, "salary" if topic == "salary" else "text")


@pytest.fixture
def model(monkeypatch):
    """Stand-in transport: records what it received and answers with `model.next`."""
    box = type("Box", (), {"calls": [], "next": None})()

    def call(text, key, *args, **kw):
        box.calls.append(text)
        kw["usage"].update({"input_tokens": 3000, "output_tokens": 400})
        return json.dumps(box.next or MODEL)
    monkeypatch.setattr(coach, "call_api", call)
    return box


def activate(b):
    sr.set_selection("perfil", "anthropic", "claude-haiku-5-5")
    providers.save_key("anthropic", KEY)
    b.post("/perfil/encuesta", {"csrf": b.csrf("/perfil"), "accion": "activar", "proveedor": "anthropic",
                                "modelo": "claude-haiku-5-5", "confirmo": "si"})


def post(b, **form):
    return b.post("/perfil/publico", {"csrf": b.csrf("/perfil/publico"), **form})


def approve(b):
    page = b.get("/perfil/publico")[2]
    post(b, accion="aprobar", hash=re.search(r'name=hash value="([0-9a-f]{64})"', page).group(1))


def state():
    return pub.load()


# ---------- the checks per sentence ----------
def test_a_sentence_the_notes_and_cv_do_not_support_is_dropped_and_counted(running, model):
    b = running.browser
    remember()
    activate(b)
    model.next = {**MODEL, "busco": [*MODEL["busco"], "Quiero dirigir 40 ingenieros en Nube Roja."]}
    post(b, accion="redactar")
    page = b.get("/perfil/publico")[2]
    assert "Nube Roja" not in page and "Descarté 1 frase" in page
    assert "tableros de ventas con SQL y Python" in page and state()["draft"]["dropped"] == 1


def test_a_model_sentence_traced_to_the_cv_but_not_to_the_notes_stays(running, model):
    b = running.browser
    remember()
    activate(b)
    model.next = {**MODEL, "acerca": ["Dirigí un equipo de 5 analistas en Banco Azul entre 2018 y 2022."]}
    post(b, accion="redactar")
    assert state()["draft"]["sections"]["acerca"] == ["Dirigí un equipo de 5 analistas en Banco Azul entre 2018 y 2022."]


def test_a_model_item_that_echoes_a_marker_never_reaches_the_text(running, model):
    b = running.browser
    remember()
    activate(b)
    model.next = {**MODEL, "titular": "Soy [name], analista de datos en [city].", "acerca": ["Escríbeme a [email]."]}
    post(b, accion="redactar")
    page = b.get("/perfil/publico")[2]
    shown = re.search(r"<pre class=said[^>]*>(.*?)</pre>", page, re.S).group(1)  # the sent-text details also hold markers
    assert "[" not in shown and "Descarté 2 frases" in page


@pytest.mark.parametrize("sentence", [
    "Mi correo es ana@ejemplo.test.", "Llámame al 55 1234 5678.", "Escríbeme al +52 (81) 1234 5678.",
    "Soy [name], analista de datos en [city].", "Escríbeme a [email].",
    "Escríbeme a [correo omitido].", "Llámame al [teléfono omitido].", "Mi sitio: [enlace omitido].",
    "Quiero ganar 60 mil al mes.", "Gano 50 al día.", "Busco un sueldo de 900000 MXN.", "Cobro 50 dólares la hora.",
    "Aprendí mucho de mi colega Marta Ríos.", "Aprendí de la jefa Marta cada día.",
])
def test_salary_contact_and_other_peoples_names_are_never_public_text(sentence):
    assert pub.unsafe(sentence, CV)


@pytest.mark.parametrize("sentence", ["Dirigí un equipo de 5 analistas en Banco Azul entre 2018 y 2022.",
                                       "Construí tableros de ventas con SQL y Python.",
                                       "Quiero ganar experiencia en producto.", "Manejo Power BI y Excel.", "Soy Ana, analista de datos.",
                                       "Quiero aprender Machine Learning.", "Domino Python [avanzado].", "Gestioné el cobro a clientes.",
                                       "Soy Ana Prueba y explico datos."])
def test_ordinary_career_text_is_not_mistaken_for_contact_salary_or_a_name(sentence):
    assert pub.unsafe(sentence, CV) == ""


def test_notes_with_salary_contact_or_a_name_never_reach_the_screen_or_the_files(running, model):
    b = running.browser
    remember(public="Soy analista de datos con gusto por explicar. Mi correo es ana@ejemplo.test. Llámame al 55 1234 5678.",
             do="Quiero construir tableros de ventas con SQL y Python. Quiero ganar 60 mil al mes. Aprendí mucho de mi colega Marta Ríos.")
    post(b, accion="armar")
    approve(b)
    seen = b.get("/perfil/publico")[2]
    files = b.get("/perfil/publico/pagina")[2] + b.get("/perfil/publico/md")[2]
    for leak in ("ana@ejemplo.test", "5512345678", "55 1234 5678", "60 mil", "Marta", "45 mil"):
        assert leak not in seen.replace("Ana Prueba", "") and leak not in files
    assert "No van: tu sueldo mínimo, tu correo ni tu teléfono" in seen
    assert state()["draft"]["dropped"] == 4  # email, phone, salary and the colleague


# ---------- without a model ----------
def test_without_a_model_the_sections_are_the_notes_as_written_and_nothing_is_sent(running, model):
    b = running.browser
    remember()
    post(b, accion="armar")
    draft = state()["draft"]
    assert draft["via"] == "notas" and model.calls == []
    assert draft["sections"] == {"titular": ["Soy analista de datos con gusto por explicar."],
                                 "acerca": ["Me importa que los números se entiendan."],
                                 "busco": ["Quiero construir tableros de ventas con SQL y Python."],
                                 "fortalezas": ["Explicar datos con claridad", "Construir tableros de ventas"],
                                 "aprender": ["Quiero aprender Rust"]}
    assert "# Ana Prueba\nSoy analista de datos con gusto por explicar.\nMonterrey" in b.get("/perfil/publico")[2]


# ---------- the approval ----------
def test_approval_records_time_and_hash_and_any_change_to_text_or_memory_voids_it(running, model):
    b = running.browser
    remember()
    post(b, accion="armar")
    assert pub.status(state(), memoria.load(), pub.master_text(), prefill.load_data()) == "none"
    approve(b)
    on_screen = html.unescape(re.search(r"<pre class=said[^>]*>(.*?)</pre>", b.get("/perfil/publico")[2], re.S).group(1))
    assert on_screen.startswith("# Ana Prueba\nSoy analista de datos")
    assert state()["approved"]["hash"] == hashlib.sha256(on_screen.encode()).hexdigest()
    assert re.match(r"\d{4}-\d\d-\d\dT", state()["approved"]["at"])
    check = lambda: pub.status(state(), memoria.load(), pub.master_text(), prefill.load_data())  # noqa: E731
    assert check() == "valid" and b.get("/perfil/publico/md")[0] == 200
    post(b, accion="incluir", s_titular="si", s_acerca="si", s_busco="si")  # the text changes: two sections leave
    assert check() == "none" and b.get("/perfil/publico/md")[0] == 303  # the approval went with the old text
    post(b, accion="incluir", **{f"s_{s}": "si" for s in pub.SECTIONS})
    assert check() == "none"  # an approval is lost when the text changes; the same words again need a new yes
    approve(b)
    assert check() == "valid"
    add_note("learn", "Quiero aprender Go")
    assert check() == "void" and b.get("/perfil/publico/pagina")[0] == 303  # the notes changed under the approved text
    assert "Tus notas o tu CV cambiaron" in b.get("/perfil/publico")[2]


def test_a_page_read_before_the_text_changed_cannot_approve_it(running, model):
    b = running.browser
    remember()
    post(b, accion="armar")
    page = b.get("/perfil/publico")[2]
    old = re.search(r'name=hash value="([0-9a-f]{64})"', page).group(1)
    post(b, accion="incluir", s_titular="si")
    post(b, accion="aprobar", hash=old)
    assert state()["approved"] is None


def test_a_changed_cv_voids_the_approval_too(running, model, tmp_path):
    b = running.browser
    remember()
    post(b, accion="armar")
    approve(b)
    (tmp_path / "cv" / "maestro.md").write_text(CV + "- Otro logro.\n", encoding="utf-8")
    assert pub.status(state(), memoria.load(), pub.master_text(), prefill.load_data()) == "void"


# ---------- what leaves ----------
def test_nothing_leaves_before_approval(running, model):
    b = running.browser
    remember()
    post(b, accion="armar")
    assert b.get("/perfil/publico/pagina")[0] == 303 and b.get("/perfil/publico/md")[0] == 303
    assert "Copiar texto" not in b.get("/perfil/publico")[2]


def test_the_downloads_hold_only_the_approved_text_and_the_page_is_self_contained(running, model):
    b = running.browser
    remember()
    post(b, accion="armar")
    post(b, accion="incluir", s_titular="si", s_busco="si", s_fortalezas="si")
    approve(b)
    status, headers, md = b.get("/perfil/publico/md")
    assert status == 200 and md == state()["approved"]["text"] == (
        "# Ana Prueba\nSoy analista de datos con gusto por explicar.\nMonterrey\n\n"
        "## Qué busco\nQuiero construir tableros de ventas con SQL y Python.\n\n"
        "## Fortalezas\n- Explicar datos con claridad\n- Construir tableros de ventas\n")
    assert 'filename="perfil-publico.md"' in str(headers)
    status, headers, page = b.get("/perfil/publico/pagina")
    assert status == 200 and 'filename="perfil-publico.html"' in str(headers)
    assert "<li>Explicar datos con claridad</li>" in page and "<h2>Qué busco</h2>" in page
    assert "Me importa que los números" not in page and "Rust" not in page  # sections left out stay out
    assert not re.search(r"<script|https?:|@import|url\(|<link|<img", page)


def test_the_html_page_escapes_the_text(running, model):
    markup = pub.page("# Ana <b>Prueba</b>\nSoy <script>x</script> analista\n")
    assert "<script>" not in markup and "&lt;script&gt;" in markup


# ---------- the screen ----------
def test_the_screen_shows_the_exact_text_one_checkbox_per_section_and_what_never_goes(running, model):
    b = running.browser
    remember()
    post(b, accion="armar")
    page = b.get("/perfil/publico")[2]
    assert page.count("name=s_") == 5 and "Aprobar este texto" in page
    assert "No van: tu sueldo mínimo, tu correo ni tu teléfono." in page and "Hunter no abre LinkedIn" in page
    assert "Tu perfil público" in b.get("/perfil/memoria")[2] and "Tu perfil público" in b.get("/perfil/encuesta")[2]


def test_the_model_call_sends_notes_and_cv_but_never_name_city_contact_or_salary(running, model):
    b = running.browser
    remember(public="Soy Ana Prueba y explico datos. Escríbeme a ana@ejemplo.test o al 55 1234 5678. "
                    "Vivo en Monterrey. Quiero ganar 60 mil al mes. Me importa que los números se entiendan.")
    activate(b)
    post(b, accion="redactar")
    sent = model.calls[0]
    assert "Me importa que los números se entiendan" in sent and "tableros de ventas" in sent and "Dirigí un equipo" in sent
    for secret in ("Ana Prueba", "Monterrey", "ana@ejemplo.test", "5512345678", "55 1234 5678", "60 mil", "45 mil"):
        assert secret not in sent
    assert "[city]" in sent and "Ver lo que recibió Anthropic" in b.get("/perfil/publico")[2]


def test_a_model_failure_changes_nothing_and_says_why(running, model, monkeypatch):
    b = running.browser
    remember()
    activate(b)
    post(b, accion="armar")
    before = state()["draft"]

    def broken(*a, **k):
        raise coach.APIError("http", "El modelo no contestó. No se guardó nada.")
    monkeypatch.setattr(coach, "call_api", broken)
    post(b, accion="redactar")
    assert state()["draft"] == before and "No pude consultar Claude." in b.get("/perfil/publico")[2]


def test_without_activation_the_model_is_not_called(running, model):
    b = running.browser
    remember()
    post(b, accion="redactar")
    assert model.calls == [] and state()["draft"] is None


def test_erasing_everything_erases_the_public_profile_too(running, model):
    b = running.browser
    remember()
    post(b, accion="armar")
    approve(b)
    memoria.erase_all()
    assert state() == {"version": 1, "draft": None, "approved": None}


def test_a_corrupt_memory_is_not_moved_or_read_as_empty_by_the_public_profile(running):
    b = running.browser
    remember()
    post(b, accion="armar")
    page = b.get("/perfil/publico")[2]
    text_hash = re.search(r'name=hash value="([0-9a-f]{64})"', page).group(1)
    path = Path(memoria.PATH)
    path.write_text("{roto", encoding="utf-8")
    original = path.read_bytes()
    names = sorted(p.name for p in path.parent.iterdir())
    for action in ("armar", "aprobar"):
        form = {"accion": action, **({"hash": text_hash} if action == "aprobar" else {})}
        status, _, _ = post(b, **form)
        assert status == 303
        page = b.get("/perfil/publico")[2]
        assert '<p class="flash err">No pude leer perfil.json; no lo sobrescribí.</p>' in page
        assert '<p class="flash err">Hunter todavía no tiene notas tuyas para escribirlo.</p>' not in page
        assert path.read_bytes() == original
        assert sorted(p.name for p in path.parent.iterdir()) == names
    for route in ("/perfil/publico/md", "/perfil/publico/pagina"):
        status, _, _ = b.get(route)
        assert status == 303
        page = b.get("/perfil/publico")[2]
        assert '<p class="flash err">No pude leer perfil.json; no lo sobrescribí.</p>' in page
        assert '<p class="flash err">Ese texto no está aprobado: léelo y apruébalo primero.</p>' not in page
        assert path.read_bytes() == original
        assert sorted(p.name for p in path.parent.iterdir()) == names


def test_a_profile_without_notes_sends_the_person_to_the_conversation(running, model):
    page = running.browser.get("/perfil/publico")[2]
    assert "todavía no tiene notas tuyas" in page and "Aprobar este texto" not in page


def test_the_private_file_is_readable_only_by_the_person(running, model):
    remember()
    post(running.browser, accion="armar")
    assert oct(os.stat(pub.path()).st_mode & 0o777) == "0o600"


# ---------- third UX wave: the public profile lives in Biblioteca ----------
def _main(page):
    return page.split("<main", 1)[1]


def test_the_public_profile_is_the_fourth_view_of_biblioteca_beside_the_other_three(running):
    page = running.browser.get("/perfil/publico")[2]
    side = page.split("<nav class=side aria-label=Principal>")[1].split("</nav>")[0]
    assert ('<a href="/banco">Historias' in side and '<a href="/contactos">Contactos' in side
            and '<a aria-current=page href="/perfil/publico">Tu perfil público</a>' in side)
    assert '<p class=screen-eyebrow>Biblioteca</p>' in page


def test_the_three_facts_are_visible_before_any_draft_exists(running, model):
    page = running.browser.get("/perfil/publico")[2]
    for fact in ("Qué lee", "Qué nunca sale", "Quién lo recibe"):
        assert f"<dt>{fact}</dt>" in page
    assert "Nadie" in page and "No van: tu sueldo mínimo, tu correo ni tu teléfono." in page


def test_the_recipient_fact_names_the_company_once_a_model_is_activated(running, model):
    b = running.browser
    remember()
    activate(b)
    page = b.get("/perfil/publico")[2]
    assert "Anthropic (EE. UU.) recibe" in page.split("<dt>Quién lo recibe</dt>")[1].split("</dd>")[0]


def test_only_the_next_step_is_filled_with_a_model_activated(running, model):
    b = running.browser
    remember()
    activate(b)
    filled = lambda: _main(b.get("/perfil/publico")[2]).count('class="btn p"')
    assert filled() == 1  # Redactarlo
    post(b, accion="redactar")
    assert filled() == 1  # Aprobar este texto, not Redactarlo otra vez too
    approve(b)
    assert filled() == 1  # Copiar texto
