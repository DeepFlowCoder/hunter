"""The master CV made in Hunter: someone who starts in Bienvenida can have a master and ask for drafts without leaving
the app (no Finder, no text editor).

Intent: the master comes from the person's own CV, read on this Mac with no model, or from what they type; it is
saved only on their click, the master it replaces is kept with its date, and drafts that refused for lack of a master
go through once it exists. All CVs here are synthetic.
"""
import json
import os
import stat
import urllib.parse

import pytest

from tooling import cv_master, documents, drafting, providers
from tests.test_app import running, _wizard_form  # noqa: F401 (fixture)
from tests.test_discover import env  # noqa: F401 (fixture)
from tests.test_drafting import MASTER
from tests.test_por_enviar import FakeApi, batch, confirm, drafts_of, outcomes, review  # noqa: F401 (fixture)
from tests.test_recordings import raw_upload

# pdftotext -layout output of a synthetic one-page CV: centred name, padded columns, a bullet glyph.
PDF_TEXT = """          Lucía Prueba Ejemplo
Gerente de Operaciones
Monterrey, México  |   lucia.prueba@example.com


EXPERIENCIA
Gerente de Operaciones — Ejemplo Logística S.A.
Monterrey   |   2020 – 2024
   • Lideré un equipo de 12 personas.
     Reduje el tiempo de entrega de 5 a 3 días.
Habilidades técnicas
SQL, Python, Excel
"""


def _upload(b, path, name, data, page):
    return raw_upload(b, path + "?" + urllib.parse.urlencode({"nombre": name}), data, b.csrf(page))


def test_markdown_marks_the_name_sections_and_bullets_and_keeps_every_word_in_order():
    md = cv_master.markdown(PDF_TEXT)
    assert md.splitlines() == [
        "# Lucía Prueba Ejemplo", "Gerente de Operaciones", "Monterrey, México | lucia.prueba@example.com", "",
        "## EXPERIENCIA", "Gerente de Operaciones — Ejemplo Logística S.A.", "Monterrey | 2020 – 2024",
        "- Lideré un equipo de 12 personas.", "Reduje el tiempo de entrega de 5 a 3 días.", "",
        "## Habilidades técnicas", "SQL, Python, Excel"]
    words = lambda text: [w for w in text.replace("•", " ").split() if w not in {"#", "##", "-"}]
    assert words(md) == words(PDF_TEXT)


def test_a_cv_already_in_markdown_stays_as_written():
    assert cv_master.markdown(MASTER + "\n\n") == MASTER
    assert cv_master.markdown("Intro line\n## Experiencia\r\n- Hice algo.  \n") == "Intro line\n## Experiencia\n- Hice algo.\n"


def test_from_file_reads_a_pdf_through_the_mac_reader_and_refuses_an_empty_one(tmp_path):
    pdf = tmp_path / "cv.pdf"
    pdf.write_bytes(b"%PDF-synthetic")

    class Read:
        returncode, stdout = 0, PDF_TEXT.encode()
    assert cv_master.from_file(pdf, runner=lambda *a, **k: Read).startswith("# Lucía Prueba Ejemplo\n")

    class Blank:
        returncode, stdout = 0, b"  \n\f\n"
    with pytest.raises(ValueError, match="No encontré texto"):
        cv_master.from_file(pdf, runner=lambda *a, **k: Blank)


def test_save_is_private_keeps_the_replaced_master_with_its_date_and_skips_the_same_text():
    master = cv_master.path()
    assert cv_master.save("# Uno\r\n- Primero.\n\n", "2026-12-01") is True
    assert master.read_text(encoding="utf-8") == "# Uno\n- Primero.\n"
    assert stat.S_IMODE(os.stat(master).st_mode) == 0o600
    assert cv_master.save("# Uno\n- Primero.", "2026-12-01") is False
    assert not (master.parent / documents.ARCHIVE).exists()
    assert cv_master.save("# Dos\n", "2026-12-01") is True
    assert cv_master.save("# Tres\n", "2026-12-01") is True
    archive = master.parent / documents.ARCHIVE
    assert sorted(p.name for p in archive.iterdir()) == ["maestro_2026-12-01.md", "maestro_2026-12-01_1.md"]
    assert (archive / "maestro_2026-12-01.md").read_text(encoding="utf-8") == "# Uno\n- Primero.\n"
    assert (archive / "maestro_2026-12-01_1.md").read_text(encoding="utf-8") == "# Dos\n"
    assert master.read_text(encoding="utf-8") == "# Tres\n"
    with pytest.raises(ValueError, match="vacío"):
        cv_master.save(" \n\n", "2026-12-01")
    assert master.read_text(encoding="utf-8") == "# Tres\n"
    assert "maestro_2026-12-01.md" not in str(documents.stale_pdfs())


def test_documentos_maestro_creates_the_master_from_a_cv_only_on_save(running, monkeypatch):
    b = running.browser
    monkeypatch.setattr(providers, "call", lambda *a, **k: pytest.fail("the master must not call a model"))
    page = b.get("/documentos?seccion=maestro")[2]
    assert "Crea tu CV maestro" in page and 'data-subida="/documentos/maestro/subir"' in page
    assert "Escribir una variante" not in page and "Regenerar PDF" not in page
    status, answer = _upload(b, "/documentos/maestro/subir", "cv.txt", PDF_TEXT.encode(), "/documentos?seccion=maestro")
    assert status == 200 and json.loads(answer)["url"] == "/documentos/maestro"
    editor = b.get("/documentos/maestro")[2]
    assert "Leí tu CV en este Mac" in editor and "# Lucía Prueba Ejemplo\n" in editor and "## EXPERIENCIA" in editor
    assert not cv_master.exists()  # read, shown, not saved
    status, headers, _ = b.post("/documentos/maestro", {"csrf": b.csrf("/documentos/maestro"),
                                                        "texto": cv_master.markdown(PDF_TEXT)})
    assert status == 303 and headers["Location"] == "/documentos?seccion=maestro"
    assert cv_master.path().read_text(encoding="utf-8") == cv_master.markdown(PDF_TEXT)
    page = b.get("/documentos?seccion=maestro")[2]
    assert "CV maestro guardado." in page and "Crea tu CV maestro" not in page
    assert "Editar tu CV maestro" in page and "Regenerar PDF" in page
    editor = b.get("/documentos/maestro")[2]  # the picked CV left the session once saved
    assert "Leí tu CV" not in editor and "copia del actual, con su fecha" in editor


def test_an_unreadable_upload_and_an_empty_save_say_why_and_keep_the_typed_text(running):
    b = running.browser
    status, answer = _upload(b, "/documentos/maestro/subir", "cv.exe", b"MZ", "/documentos?seccion=maestro")
    assert status == 400 and "no sirve aquí" in json.loads(answer)["error"]
    status, _, page = b.post("/documentos/maestro", {"csrf": b.csrf("/documentos/maestro"), "texto": "   "})
    assert status == 200 and "Tu CV maestro está vacío" in page and not cv_master.exists()


def test_drafts_refused_for_a_missing_master_go_through_once_it_is_made_in_hunter(batch, monkeypatch, tmp_path):
    env, keys = batch
    b = env.browser
    os.remove(cv_master.path())  # batch's material comes with a master; this person has none yet
    variant = tmp_path / "cv-variants" / "Program-Regulated.md"
    written = variant.read_text(encoding="utf-8")
    variant.unlink()  # nor the variant these roles use
    status, headers, _ = b.post("/por-enviar/revisar", {"csrf": b.csrf()})
    assert status == 303 and headers["Location"] == "/por-enviar"
    page = b.get("/por-enviar")[2]
    assert "Falta tu CV maestro: sin él no hay contra qué verificar un borrador. Créalo en Biblioteca → Documentos → Maestro." in page
    assert "data/cv/maestro.md" not in page
    typed = MASTER.replace("# Ana Ficticia\n", "Ana Ficticia\n").replace("## ", "")
    assert _upload(b, "/documentos/maestro/subir", "cv.txt", typed.encode(), "/documentos?seccion=maestro")[0] == 200
    editor = b.get("/documentos/maestro")[2]
    assert "# Ana Ficticia" in editor
    assert b.post("/documentos/maestro", {"csrf": b.csrf("/documentos/maestro"), "texto": cv_master.markdown(typed)})[0] == 303
    b.post("/por-enviar/revisar", {"csrf": b.csrf()})
    page = b.get("/por-enviar")[2]
    assert "Falta tu CV maestro" not in page and ("Falta tu variante Program-Regulated del CV, la que usa esta vacante. "
                                                  "Escríbela con Claude desde tu CV maestro en Biblioteca → Documentos → Maestro.") in page
    variant.write_text(written, encoding="utf-8")  # what «Escribir una variante con Claude» saves (tests/test_cv_gen.py)
    text, token = review(b)
    assert "Revisar antes de preparar 3 vacantes" in text and "Built a capacity model in SQL" in text
    api = FakeApi()
    monkeypatch.setattr(drafting.coach, "call_api", api)
    lote = confirm(env, token)
    assert len(api.requests) == 6 and drafts_of(env, keys) == [1, 1, 1] and drafts_of(env, keys, "cv") == [1, 1, 1]
    assert outcomes(lote) == {k: {"cv": "saved", "nota": "saved"} for k in keys}


def test_bienvenida_keeps_the_cv_read_as_the_master_when_the_person_leaves_it_ticked(running, monkeypatch):
    b = running.browser
    monkeypatch.setattr(providers, "call", lambda *a, **k: pytest.fail("the CV must not call a model"))
    status, _ = _upload(b, "/bienvenida/cv/subir", "cv.txt", PDF_TEXT.encode(), "/bienvenida")
    assert status == 200 and not cv_master.exists()
    step3 = b.get("/bienvenida?paso=3&base=ai-fde&pais=MX&ciudades=Monterrey")[2]
    assert "Guardar el texto de mi CV como mi CV maestro" in step3 and "name=guardar_maestro value=1 checked" in step3
    assert "# Lucía Prueba Ejemplo" in step3
    assert b.post("/bienvenida", _wizard_form(b, pais="MX", ciudades="Monterrey", guardar_maestro="1"))[0] == 303
    assert os.path.isfile(os.path.join(running.profiles, "datos.yaml"))
    assert cv_master.path().read_text(encoding="utf-8") == cv_master.markdown(PDF_TEXT)
    assert "Guardé tu CV maestro; lo corriges en Biblioteca → Documentos → Maestro." in b.get("/")[2]


def test_bienvenida_saves_no_master_when_unticked_or_when_one_exists(running):
    b = running.browser
    assert _upload(b, "/bienvenida/cv/subir", "cv.txt", PDF_TEXT.encode(), "/bienvenida")[0] == 200
    assert b.post("/bienvenida", _wizard_form(b, pais="MX", ciudades="Monterrey"))[0] == 303
    assert not cv_master.exists()
    cv_master.save("# Mi maestro\n", "2026-12-01")
    page = b.get("/bienvenida")[2]
    assert "eliges si su texto queda como tu CV maestro" not in page
    assert _upload(b, "/bienvenida/cv/subir", "cv.txt", PDF_TEXT.encode(), "/bienvenida")[0] == 200
    assert "guardar_maestro" not in b.get("/bienvenida?paso=3&base=ai-fde&pais=MX&ciudades=Monterrey")[2]
    assert b.post("/bienvenida", _wizard_form(b, name="otro", pais="MX", ciudades="Monterrey", guardar_maestro="1"))[0] == 303
    assert cv_master.path().read_text(encoding="utf-8") == "# Mi maestro\n"


def test_finder_on_the_library_makes_its_missing_folder_private():
    calls = []
    assert not os.path.exists(documents.CV_ROOT)
    documents.open_finder(None, lambda args, **kw: calls.append(args) or type("Done", (), {"returncode": 0}))
    assert calls == [["/usr/bin/open", "--", str(documents.CV_ROOT.resolve())]]
    assert stat.S_IMODE(os.stat(documents.CV_ROOT).st_mode) == 0o700
