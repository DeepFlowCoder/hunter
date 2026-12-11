"""Every generated document gets a PDF beside its editable source. Synthetic data only."""
import os
from pathlib import Path
import sys
import urllib.parse

import pytest

from tooling import app, applications as a, documents as d, drafting, prefill, prep
from tooling import app_core
from tests.test_discover import env, TODAY  # noqa: F401
from tests.test_documents import prepared  # noqa: F401
from tests.test_drafting import drafted, Store, fake_api, OUTPUT  # noqa: F401
from tests.test_app import running, _key  # noqa: F401
from tests.test_applications import row as make_row, saved_row

# Stands in for Chrome: writes "%PDF-" plus the printed HTML and the %%EOF trailer,
# so tests can see which source was rendered. FAKE_CHROME_FAIL makes it fail like a
# crash before printing; FAKE_CHROME_EXIT is its exit status after writing, and
# FAKE_CHROME_CUT writes only the first half of the file.
FAKE_CHROME = f"""#!{sys.executable}
import os, sys, urllib.parse
if os.environ.get("FAKE_CHROME_FAIL"):
    sys.exit(1)
out = next(a.split("=", 1)[1] for a in sys.argv if a.startswith("--print-to-pdf="))
page = urllib.parse.unquote(sys.argv[-1].replace("file://", ""))
pdf = b"%PDF-fake\\n" + open(page, "rb").read() + b"\\n%%EOF\\n"
open(out, "wb").write(pdf[:len(pdf) // 2] if os.environ.get("FAKE_CHROME_CUT") else pdf)
sys.exit(int(os.environ.get("FAKE_CHROME_EXIT", "0")))
"""


@pytest.fixture
def chrome(tmp_path, monkeypatch):
    path = tmp_path / "fake-chrome"
    path.write_text(FAKE_CHROME)
    path.chmod(0o755)
    monkeypatch.setattr(d, "CHROMES", (str(path),))
    return path


def _older(path):
    os.utime(path, (1, 1))


def test_prepare_prints_the_cv_but_not_the_unfinished_note(chrome, env):
    variants = Path(a.VARIANTS_DIR)
    variants.mkdir(parents=True)
    (variants / "AI-Builder.md").write_text("# Synthetic CV\n\n## Experience\n\n- Built **synthetic** tools.\n")
    r = make_row(env)
    a.prepare(r, {"cv_variant": "AI-Builder"}, TODAY)
    r = saved_row(env, r)
    root = d.role_root(r)
    pdf = root / "CV" / "CV_Fictional_AI-Builder.pdf"
    assert pdf.read_bytes().startswith(b"%PDF-") and b"<strong>synthetic</strong>" in pdf.read_bytes()
    assert oct(pdf.stat().st_mode & 0o777) == "0o600"
    assert not (root / "CoverLetter_Fictional.pdf").exists()
    states = {e["pdf"]: e["state"] for e in d.role_pdfs(root)}
    assert states == {"CV/CV_Fictional_AI-Builder.pdf": "listo", "CoverLetter_Fictional.pdf": "por_completar"}
    assert d.current_pdf(root, "cv")["editable"] == "CV/CV_Fictional_AI-Builder.docx"
    assert not [p for p in root.rglob(".pdf-*")]  # no temporary file left behind


def test_edited_source_is_stale_then_reprinted_from_the_newest_editable(prepared, chrome):
    _, r, _ = prepared  # prepared without Chrome: the reason is recorded, nothing printed
    root = d.role_root(r)
    cv = d.current_pdf(root, "cv")
    assert cv["state"] == "falta" and "Chrome" in cv["error"]
    made, failed = d.ensure_pdfs(root)
    assert made == ["CV/CV_Fictional_AI-Builder.pdf"] and failed == []
    assert d.current_pdf(root, "cv")["error"] == ""
    pdf = root / made[0]
    _older(pdf)
    (root / "CV" / "CV_Fictional_AI-Builder.docx").write_bytes(d._docx("# Synthetic human edits in Word"))
    assert d.current_pdf(root, "cv")["state"] == "desactualizado" and d.is_stale(pdf)
    d.ensure_pdfs(root)
    assert b"Synthetic human edits in Word" in pdf.read_bytes() and not d.is_stale(pdf)
    note = root / "CoverLetter_Fictional.md"
    note.write_text("# Carta\n\nSynthetic finished note.\n")
    assert d.ensure_pdfs(root)[0] == ["CoverLetter_Fictional.pdf"]


def test_failed_print_keeps_the_previous_pdf_and_says_why(chrome, prepared, monkeypatch):
    _, r, _ = prepared
    root = d.role_root(r)
    d.ensure_pdfs(root)
    pdf = root / "CV" / "CV_Fictional_AI-Builder.pdf"
    before = pdf.read_bytes()
    _older(pdf)
    monkeypatch.setenv("FAKE_CHROME_FAIL", "1")
    made, failed = d.ensure_pdfs(root)
    assert made == [] and failed == ["Chrome no pudo generar CV_Fictional_AI-Builder.pdf; el anterior se conserva."]
    assert pdf.read_bytes() == before
    entry = d.current_pdf(root, "cv")
    assert entry["state"] == "desactualizado" and "el anterior se conserva" in entry["error"]
    monkeypatch.setattr(d, "CHROMES", ())
    _, failed = d.ensure_pdfs(root)
    assert "No encontré Google Chrome" in failed[0] and pdf.read_bytes() == before


def test_a_sent_copy_with_the_same_name_is_never_reprinted(chrome, prepared):
    _, r, _ = prepared
    root = d.role_root(r)
    legacy = root / "CV" / "CV_Fictional_AI-Builder.pdf"  # frozen before sent copies got "_enviado"
    legacy.write_bytes(b"%PDF-synthetic sent long ago")
    (root / ".sent-documents.json").write_text('[{"path": "CV/CV_Fictional_AI-Builder.pdf", "kind": "cv"}]')
    _older(legacy)
    assert d.current_pdf(root, "cv")["state"] == "enviado"
    assert d.ensure_pdfs(root) == ([], [])
    assert legacy.read_bytes() == b"%PDF-synthetic sent long ago"


def test_claude_drafts_and_interview_prep_come_with_their_pdf(chrome, drafted):
    _, row, result = drafted
    root = d.role_root(row)
    snapshot = drafting.preview(row, result, "application")
    saved = drafting.draft(row, result, "application", snapshot, True, TODAY, keychain=Store(), api=fake_api(OUTPUT, []))
    relative = drafting.approve_cv(row, result, saved["id"], {"0"}, TODAY)
    assert b"Deployed an LLM support agent" in (root / relative.replace(".md", ".pdf")).read_bytes()
    drafting.edit(row, result, saved["id"], "note", OUTPUT["cover_note"].replace(" Llevo 10 años liderando equipos.", ""))
    note = drafting.approve_note(row, result, saved["id"], TODAY)
    assert (root / note.replace(".md", ".pdf")).read_bytes().startswith(b"%PDF-")
    assert d.current_pdf(root, "cv")["source"] == relative
    relative, created = prep.save(row, prep.build(row, "Technical", "# JD\n---\nSynthetic.", debriefs=[]), TODAY)
    assert created and (root / relative.replace(".md", ".pdf")).read_bytes().startswith(b"%PDF-")


def test_prefill_never_uploads_a_pdf_older_than_its_edited_source(chrome, prepared):
    _, r, _ = prepared
    root = d.role_root(r)
    d.ensure_pdfs(root)
    pdf = root / "CV" / "CV_Fictional_AI-Builder.pdf"
    assert prefill.choose_pdf(r, "AI-Builder")[0] == pdf
    _older(pdf)
    path, reason = prefill.choose_pdf(r, "AI-Builder")
    assert path is None and "Regenerar PDF" in reason


def test_vacancy_and_documents_offer_the_pdf_first(chrome, running, monkeypatch):
    b, e = running.browser, running
    key = _key(e, "Senior Program Manager, Operations")
    token = b.csrf()
    k = urllib.parse.quote(key, safe="")
    variants = Path(a.VARIANTS_DIR)
    variants.mkdir(parents=True, exist_ok=True)
    (variants / "Program-Regulated.md").write_text("# Synthetic CV\n\n- Synthetic line.\n")
    b.post("/disposicion", dict(csrf=token, k=key, d="aplicar"))
    r = app_core.find_row(key, e.targets)
    root = d.role_root(r)
    assert d.current_pdf(root, "cv")["state"] == "listo"
    page = b.get(f"/vacante?k={k}&paso=1")[2]
    assert "Abrir PDF del CV" in page and "Descargar el editable" in page
    assert page.count("class=\"btn p\"") + page.count("class=btn p") <= 1
    assert "Descargar nota por completar" in page and "Su PDF se genera cuando la terminas" in page
    docs = b.get(f"/documentos?k={k}")[2]
    assert "Abrir PDF" in docs and "Descargar en Word" in docs and "Ver texto" in docs
    pdf = root / d.current_pdf(root, "cv")["pdf"]
    _older(pdf)
    page = b.get(f"/vacante?k={k}&paso=1")[2]
    assert "Cambiaste el documento después de generar su PDF." in page and "Regenerar PDF" in page
    assert "PDF desactualizado" in b.get(f"/documentos?k={k}")[2]
    assert b.post("/documentos/regenerar", dict(k=key, volver="vacante"))[0] == 403
    status, hdrs, _ = b.post("/documentos/regenerar", dict(csrf=token, k=key, volver="vacante"))
    assert status == 303 and hdrs["Location"] == f"/vacante?k={k}"
    assert "PDF listo: CV de esta vacante." in b.get(f"/vacante?k={k}&paso=1")[2]
    _older(pdf)
    monkeypatch.setenv("FAKE_CHROME_FAIL", "1")
    b.post("/documentos/regenerar", dict(csrf=token, k=key))
    assert "No se pudo generar el PDF" in b.get(f"/documentos?k={k}")[2]
    status, hdrs, body = b.get(f"/documentos/archivo?k={k}&ruta=" + urllib.parse.quote(str(pdf.relative_to(root)), safe="") + "&ver=1")
    assert status == 200 and hdrs["Content-Disposition"].startswith("inline")


# Stands in for Hunter's window program: `busqueda --pdf in.html out.pdf`.
FAKE_WEBKIT = f"""#!{sys.executable}
import os, sys
assert sys.argv[1] == "--pdf", sys.argv
if os.environ.get("FAKE_WEBKIT_FAIL"):
    sys.exit(1)
open(sys.argv[3], "wb").write(b"%PDF-webkit\\n" + open(sys.argv[2], "rb").read())
"""


@pytest.fixture
def webkit(tmp_path, monkeypatch):
    path = tmp_path / "busqueda"
    path.write_text(FAKE_WEBKIT)
    path.chmod(0o755)
    monkeypatch.setenv("BUSQUEDA_VENTANA", str(path))
    return path


# PDFs come from Chrome when it is installed, otherwise from the WebKit of the Mac.
def test_without_chrome_the_pdf_comes_from_the_window_programs_webkit(webkit, tmp_path):
    target = tmp_path / "CV_Fictional.pdf"
    d.render_pdf("# Ana Ficticia\n\n- Built **synthetic** tools.\n", target)
    data = target.read_bytes()
    assert data.startswith(b"%PDF-webkit") and b"<h1>Ana Ficticia</h1>" in data


def test_chrome_wins_when_both_are_available(chrome, webkit, tmp_path):
    target = tmp_path / "CV_Fictional.pdf"
    d.render_pdf("# Ana Ficticia\n", target)
    assert target.read_bytes().startswith(b"%PDF-fake")  # Chrome's stand-in, not WebKit's


def test_a_failed_webkit_print_keeps_the_previous_pdf_and_names_the_engine(webkit, tmp_path, monkeypatch):
    target = tmp_path / "CV_Fictional.pdf"
    target.write_bytes(b"%PDF-previous")
    monkeypatch.setenv("FAKE_WEBKIT_FAIL", "1")
    with pytest.raises(ValueError, match="WebKit no pudo generar CV_Fictional.pdf; el anterior se conserva"):
        d.render_pdf("# Ana\n", target)
    assert target.read_bytes() == b"%PDF-previous"


def test_neither_chrome_nor_a_window_program_explains_and_changes_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("BUSQUEDA_VENTANA", str(tmp_path / "absent"))
    target = tmp_path / "CV_Fictional.pdf"
    target.write_bytes(b"%PDF-previous")
    with pytest.raises(ValueError, match="No encontré Google Chrome"):
        d.render_pdf("# Ana\n", target)
    assert target.read_bytes() == b"%PDF-previous"


# Bug: on a heavily loaded Mac the real-Chrome test below failed in the full suite with
# "Chrome no pudo generar" although Chrome had written a whole PDF (%PDF- through %%EOF);
# only its exit status, which also covers its shutdown, was nonzero.
def test_a_whole_pdf_counts_even_when_chrome_exits_nonzero_after_writing_it(chrome, tmp_path, monkeypatch):
    target = tmp_path / "CV_Fictional.pdf"
    target.write_bytes(b"%PDF-previous")
    monkeypatch.setenv("FAKE_CHROME_EXIT", "1")
    d.render_pdf("# Ana Ficticia\n", target)
    data = target.read_bytes()
    assert data.startswith(b"%PDF-fake") and b"<h1>Ana Ficticia</h1>" in data and data.endswith(b"%%EOF\n")


def test_a_cut_off_pdf_from_a_failing_chrome_keeps_the_previous_one(chrome, tmp_path, monkeypatch):
    target = tmp_path / "CV_Fictional.pdf"
    target.write_bytes(b"%PDF-previous")
    monkeypatch.setenv("FAKE_CHROME_EXIT", "1")
    monkeypatch.setenv("FAKE_CHROME_CUT", "1")
    with pytest.raises(ValueError, match="Chrome no pudo generar CV_Fictional.pdf; el anterior se conserva"):
        d.render_pdf("# Ana Ficticia\n", target)
    assert target.read_bytes() == b"%PDF-previous"


CHROME_APP = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


@pytest.mark.skipif(not Path(CHROME_APP).is_file(), reason="Google Chrome is not installed")
def test_real_chrome_prints_selectable_text_without_browser_header(tmp_path):
    target = tmp_path / "CV_Synthetic.pdf"
    d.render_pdf("# Ana Ficticia\n\n## Experiencia\n\n- Built **synthetic** evaluation tools.\n", target, chrome=CHROME_APP)
    data = target.read_bytes()
    assert data.startswith(b"%PDF-") and b"/Font" in data and b"/ToUnicode" in data  # text, not a picture
    assert b"file://" not in data  # no URL footer


# Review finding: a server reused from `app.sh abrir` keeps the environment it started with,
# so it has to find the WebKit printer through the file the launcher leaves beside the entry link.
def test_printer_is_found_from_the_file_the_launcher_leaves(tmp_path, monkeypatch):
    printer = tmp_path / "busqueda"
    printer.write_text("#!/bin/sh\n")
    printer.chmod(0o755)
    private = tmp_path / "entrada"
    private.mkdir(mode=0o700)
    marker = private / "ventana"
    marker.write_text(str(printer) + "\n")
    monkeypatch.setattr(d, "VENTANA_ARCHIVO", marker)
    assert d._ventana() == str(printer)
    private.chmod(0o770)  # a folder others can write to is not a place to learn a program from
    assert d._ventana() is None


def test_a_printer_owned_by_another_account_is_still_used(tmp_path, monkeypatch):
    """Hunter installed by an administrator for a standard account: the program is not the person's own file."""
    printer = tmp_path / "busqueda"
    printer.write_text("#!/bin/sh\n")
    printer.chmod(0o755)
    monkeypatch.setenv("BUSQUEDA_VENTANA", str(printer))
    real_stat = type(printer).stat

    class Other:
        def __init__(self, st): self._st = st
        def __getattr__(self, k): return 0 if k == "st_uid" else getattr(self._st, k)

    monkeypatch.setattr(type(printer), "stat", lambda self, **kw: Other(real_stat(self, **kw)))
    assert d._ventana() == str(printer)


def test_printer_file_naming_something_missing_or_not_executable_is_ignored(tmp_path, monkeypatch):
    private = tmp_path / "entrada"
    private.mkdir(mode=0o700)
    marker = private / "ventana"
    monkeypatch.setattr(d, "VENTANA_ARCHIVO", marker)
    assert d._ventana() is None  # no file at all
    marker.write_text(str(tmp_path / "nope"))
    assert d._ventana() is None  # names a program that is gone
    plain = tmp_path / "plain"
    plain.write_text("x")
    marker.write_text(str(plain))
    assert d._ventana() is None  # exists but is not executable
