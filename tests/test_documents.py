import base64
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from types import SimpleNamespace
import urllib.parse

import pytest

from tooling import applications as a, datos, documents as d, pipeline_db, ui_text
from tooling import app_core
from tests.test_discover import env, TODAY  # noqa: F401
from tests.test_applications import row, saved_row
from tests.test_app import running, _db, _key  # noqa: F401


@pytest.fixture
def prepared(env):
    variants = Path(a.VARIANTS_DIR)
    variants.mkdir(parents=True)
    (variants / "AI-Builder.md").write_text("# Synthetic CV\n\nBuilt synthetic evaluation tools.\n")
    r = row(env)
    result = {"cv_variant": "AI-Builder", "profile": "ai-fde", "lane": "ai-deployment"}
    a.prepare(r, result, TODAY)
    return env, saved_row(env, r), result


def test_predictable_tree_editable_cv_and_preserved_edits(prepared):
    env, r, result = prepared
    root = d.role_root(r)
    assert all((root / name).is_dir() for name in ("CV", "Prep", "Entrevistas"))
    cv = root / "CV" / "CV_Fictional_AI-Builder.docx"
    assert a.attachment(r, "cv") == cv
    assert "Built synthetic evaluation tools." in d.text(cv)
    assert (root / "CV" / "CV_Fictional_AI-Builder.md").is_file()
    assert a.attachment(r, "nota") == root / "CoverLetter_Fictional.md"
    changes = (root / "CV" / "cambios.md").read_text()
    assert "PENDIENTE" in changes and "data/cv/maestro.md" in changes
    cv.write_bytes(d._docx("Synthetic human edits"))
    a.attachment(r, "nota").write_text("Synthetic cover edits")
    a.prepare(r, result, "2026-12-02")
    assert d.text(cv) == "Synthetic human edits"
    assert a.attachment(r, "nota").read_text() == "Synthetic cover edits"
    assert "Synthetic human edits" in d.comparison(r)
    assert "Built synthetic evaluation tools." in d.comparison(r)
    stored, = app_core.db_rows("SELECT cv_path,cl_file FROM opportunities WHERE key=?", (r["key"],))
    assert stored["cv_path"] == str(cv) and stored["cl_file"] == "CoverLetter_Fictional.md"


def test_frozen_sent_pdfs_version_without_overwriting_and_dedup_retry(prepared):
    _, r, _ = prepared
    original = b"%PDF-synthetic sent copy"
    first = d.freeze(r, "cv", original, TODAY)
    again = d.freeze(r, "cv", original, "2026-12-02")
    second = d.freeze(r, "cv", b"%PDF-synthetic revised copy", "2026-12-03")
    assert first == again and first["path"] == "CV/CV_Fictional_AI-Builder_enviado.pdf"
    assert second["path"] == "CV/CV_Fictional_AI-Builder_enviado_v2.pdf"
    assert d.file_path(r, first["path"]).read_bytes() == original
    assert hashlib.sha256(d.file_path(r, first["path"]).read_bytes()).hexdigest() == first["sha256"]
    assert len(d.receipts(r)) == 2
    assert d.freeze(r, "cover", original, TODAY)["path"] == "CoverLetter_Fictional_enviado.pdf"
    assert "PDF enviado guardado" in (d.role_root(r) / "README.md").read_text()
    assert app_core.db_rows("SELECT status FROM opportunities WHERE key=?", (r["key"],))[0]["status"] == ""
    for kind, content in (("cv", b"not a PDF"), ("../outside", original), ("cv", b"%PDF-" + b"x" * d.MAX_PDF)):
        with pytest.raises(ValueError):
            d.freeze(r, kind, content, TODAY)


def test_document_access_and_sent_copy_reject_escape_and_symlinks(prepared, tmp_path):
    _, r, _ = prepared
    outside = tmp_path / "outside.md"
    outside.write_text("Synthetic outside fixture")
    root = d.role_root(r)
    (root / "Prep" / "escape.md").symlink_to(outside)
    with pytest.raises(ValueError):
        d.file_path(r, "../../outside.md")
    with pytest.raises(ValueError):
        d.file_path(r, "Prep/escape.md")
    assert "Prep/escape.md" not in d.files(r)
    pdf = root / "CV" / "CV_Fictional_AI-Builder_enviado.pdf"
    pdf.symlink_to(outside)
    with pytest.raises(ValueError):
        d.freeze(r, "cv", b"%PDF-synthetic", TODAY)
    assert outside.read_text() == "Synthetic outside fixture"


def test_legacy_packet_and_pdf_only_variant_remain_available(env):
    variants = Path(a.LEGACY_VARIANTS_DIR)
    variants.mkdir()
    original = b"%PDF-synthetic legacy variant"
    (variants / "AI-Builder.pdf").write_bytes(original)
    r = row(env)
    a.prepare(r, {"cv_variant": "AI-Builder"}, TODAY)
    r = saved_row(env, r)
    packet, manifest = a.packet(r)
    assert a.attachment(r, "cv").read_bytes() == original
    assert not manifest["documents"]["cv"]  # never fabricate an editable CV from a PDF
    assert not list((d.role_root(r) / "CV").glob("*.pdf"))  # not yet confirmed as sent
    manifest.pop("documents")
    (packet / "packet.json").write_text(json.dumps(manifest))
    (packet / "Nota.md").write_text("Synthetic legacy note edit")
    assert a.attachment(r, "nota").read_text() == "Synthetic legacy note edit"
    with pytest.raises(ValueError, match="editable"):
        d.comparison(r)
    assert (variants / "AI-Builder.pdf").read_bytes() == original
    (variants / "AI-Builder.md").write_text("Synthetic editable added after a PDF-only packet")
    a.prepare(r, {"cv_variant": "AI-Builder"}, TODAY)
    assert a.attachment(r, "cv").suffix == ".docx"
    assert "Synthetic editable added" in d.text(a.attachment(r, "cv"))
    assert (packet / "CV.pdf").read_bytes() == original


def test_library_and_finder_only_use_known_roots(prepared):
    _, r, _ = prepared
    library = Path(d.CV_ROOT)
    (library / "maestro.md").write_text("Synthetic master CV")
    assert set(d.files()) == {"maestro.md", "variantes/AI-Builder.md"}
    calls = []
    def runner(args, **kw):
        calls.append((args, kw))
        return SimpleNamespace(returncode=0)
    d.open_finder(r, runner)
    assert calls[0][0] == ["/usr/bin/open", "--", str(d.role_root(r))]
    d.open_finder(None, runner)
    assert calls[-1][0][-1] == str(library.resolve())


def test_document_ui_auth_upload_versioning_and_preview(running, monkeypatch):
    b, e = running.browser, running
    key = _key(e, "Senior Program Manager, Operations")
    token = b.csrf()
    b.post("/disposicion", dict(csrf=token, k=key, d="aplicar"))
    r = app_core.find_row(key, e.targets)
    url = "/documentos?k=" + urllib.parse.quote(key, safe="")
    assert b.get(url, cookie=False)[0] == 403
    page = b.get(url)[2]
    assert "CoverLetter_Example-Co.md" in page and "Guardar el PDF que enviaste" in page
    assert "Registro de cambios" in page and "Abrir en Finder" in page
    form = dict(k=key, tipo="cv", pdf=base64.b64encode(b"%PDF-synthetic first").decode())
    assert b.post("/documentos/pdf", form)[0] == 403
    form["csrf"] = token
    b.post("/documentos/pdf", {**form, "pdf": "not base64"})
    assert not d.receipts(r)
    b.post("/documentos/pdf", form)
    b.post("/documentos/pdf", {**form, "pdf": base64.b64encode(b"%PDF-synthetic second").decode()})
    assert len(d.receipts(r)) == 2
    assert "_v2.pdf" in b.get(url)[2]
    sent = d.receipts(r)[0]
    download = "/documentos/archivo?k=" + urllib.parse.quote(key, safe="") + "&ruta="
    assert b.get(download + urllib.parse.quote(sent["path"], safe=""))[2] == "%PDF-synthetic first"
    assert b.get(download + "../../outside.md")[0] == 404
    note = a.attachment(r, "nota")
    note.write_text("Synthetic <script>alert(1)</script> note")
    preview = b.get(download + urllib.parse.quote(note.name, safe=""))[2]
    assert "Synthetic &lt;script&gt;" in preview and "Synthetic <script>" not in preview
    calls = []
    monkeypatch.setattr(d, "open_finder", lambda row=None, variants=False: calls.append(row["key"] if row else "library"))
    assert b.post("/documentos/finder", {"k": key})[0] == 403
    b.post("/documentos/finder", dict(k=key, csrf=token))
    assert calls == [key]
    assert _db(e, "SELECT status FROM opportunities WHERE key=?", (key,)) == [("To Apply",)]


def test_variantes_names_each_file_and_opens_the_folder_preparation_reads(running, stub_credential_store):
    # Intent: someone sent here by a role's «Falta tu CV» learns where its variant goes and what it is called, and
    # the button opens that folder; a file saved there under the name the page gives is the CV the role gets.
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")  # the test profile picks Program-Regulated
    b.post("/disposicion", {"csrf": b.csrf(), "k": key, "d": "aplicar"})
    role = "/vacante?k=" + urllib.parse.quote(key, safe="")
    warning = re.search(r'Falta tu CV[^<]*«([\w-]+)»[^<]*<a href="([^"]+)">', b.get(role)[2])
    variant, link = warning[1], warning[2]
    page = b.get(link.replace("&amp;", "&"))[2]
    assert "Cada variante va en la carpeta <b>variantes</b>" in page and "<code>Data-GTM.docx</code>" in page
    for each in pipeline_db.CV_VARIANTS:
        assert f"<li><code>{each}.docx</code> · {ui_text.VARIANTS[each]}</li>" in page
    name = re.search(rf"<code>({re.escape(variant)}\.docx)</code>", page)[1]
    variants = Path(a.VARIANTS_DIR)
    assert not variants.exists()
    status, headers, _ = b.post("/documentos/finder", {"csrf": b.csrf(), "seccion": "variantes"})
    assert (status, headers["Location"]) == (303, "/documentos?seccion=variantes")
    assert stub_credential_store.shown() == [str(variants.resolve())]
    assert stat.S_IMODE(variants.stat().st_mode) == 0o700
    assert "Carpeta variantes abierta en Finder." in b.get("/documentos?seccion=variantes")[2]
    (Path(stub_credential_store.shown()[0]) / name).write_bytes(d._docx("Synthetic programs variant"))
    b.post("/postulacion", {"csrf": b.csrf(), "k": key})
    page = b.get(role)[2]
    assert "Falta tu CV" not in page and "Descargar CV" in page
    assert "Synthetic programs variant" in d.text(a.attachment(app_core.find_row(key, running.targets), "cv"))


def test_maestro_finder_still_opens_the_cv_folder_and_returns_to_maestro(running, stub_credential_store):
    b = running.browser
    assert "name=seccion value=\"maestro\"" in b.get("/documentos?seccion=maestro")[2]
    status, headers, _ = b.post("/documentos/finder", {"csrf": b.csrf(), "seccion": "maestro"})
    assert (status, headers["Location"]) == (303, "/documentos?seccion=maestro")
    assert stub_credential_store.shown() == [str(Path(d.CV_ROOT).resolve())]
    assert not Path(a.VARIANTS_DIR).exists()


def test_library_empty_and_master_preview_do_not_write(running):
    b = running.browser
    root = Path(d.CV_ROOT)
    assert not root.exists()
    assert "Crea tu CV maestro" in b.get("/documentos?seccion=maestro")[2]
    assert not root.exists()
    root.mkdir()
    (root / "maestro.md").write_text("Synthetic master")
    assert "maestro.md" in b.get("/documentos?seccion=maestro")[2]
    assert "Synthetic master" in b.get("/documentos/archivo?ruta=maestro.md")[2]
    assert b.get("/documentos/archivo?ruta=../../outside.md")[0] == 404


def test_md_to_html_covers_cv_style_markdown():
    page = d._md_to_html("# Nombre\n\n## Experiencia\n\n### Rol\n\n- Logró **10%** y *mejoras*\n")
    assert "<h1>Nombre</h1>" in page
    assert "<h2>Experiencia</h2>" in page
    assert "<h3>Rol</h3>" in page
    assert "<li>Logró <strong>10%</strong> y <em>mejoras</em></li>" in page
    assert "size:Letter" in page and "text-transform:uppercase" in page
    escaped = d._md_to_html("# A <script> & B")
    assert "&lt;script&gt;" in escaped and "<script>" not in escaped


def test_regenerate_pdfs_rebuilds_only_md_backed_pdfs(tmp_path):
    root = Path(d.CV_ROOT)
    variants = root / "variantes"
    variants.mkdir(parents=True)
    (root / "maestro.md").write_text("# Name\n\n## Experience\n\n- Built **things** and *stuff*\n")
    (variants / "AI-Builder.md").write_text("## Skills\n\n- Synthetic\n")
    untouched = b"%PDF-original human file"
    (variants / "External.pdf").write_bytes(untouched)
    chrome = tmp_path / "chrome"
    chrome.write_text("stub executable")
    calls = []

    def runner(args, **kw):
        calls.append(args)
        target = next(a.split("=", 1)[1] for a in args if a.startswith("--print-to-pdf="))
        Path(target).write_bytes(b"%PDF-synthetic regenerated")
        return SimpleNamespace(returncode=0)

    made = d.regenerate_pdfs(runner, chrome=str(chrome))

    assert made == ["maestro.pdf", "variantes/AI-Builder.pdf"]
    assert (root / "maestro.pdf").read_bytes() == b"%PDF-synthetic regenerated"
    assert (variants / "External.pdf").read_bytes() == untouched
    assert len(calls) == 2
    assert calls[0][:3] == [str(chrome), "--headless=new", "--disable-gpu"]
    assert "--no-pdf-header-footer" in calls[0] and calls[0][-1].startswith("file://")
    # Never the person's Keychain: under a HOME without one, Chrome waits on a dialog nobody answers.
    assert "--use-mock-keychain" in calls[0]

    def failing(args, **kw):
        return SimpleNamespace(returncode=1)

    before = (root / "maestro.pdf").read_bytes()
    with pytest.raises(ValueError, match="se conserva"):
        d.regenerate_pdfs(failing, chrome=str(chrome))
    assert (root / "maestro.pdf").read_bytes() == before


def test_regenerate_pdfs_without_chrome_explains_and_changes_nothing(tmp_path):
    root = Path(d.CV_ROOT)
    root.mkdir()
    (root / "maestro.md").write_text("# Synthetic master")
    with pytest.raises(ValueError, match="Chrome"):
        d.regenerate_pdfs(chrome=str(tmp_path / "absent-chrome"))
    assert not (root / "maestro.pdf").exists()


def test_stale_pdfs_flags_md_newer_than_pdf():
    root = Path(d.CV_ROOT)
    root.mkdir()
    md = root / "maestro.md"
    md.write_text("# Synthetic master")
    pdf = root / "maestro.pdf"
    pdf.write_bytes(b"%PDF-synthetic")
    datos.layout(pdf, style=d.CV_STYLE)  # printed with today's stylesheet: only the .md date counts here
    os.utime(pdf, (1, 1))
    assert d.stale_pdfs() == ["maestro.pdf"]
    os.utime(md, (1, 1))
    assert d.stale_pdfs() == []


def test_maestro_lists_pdf_regenerates_and_serves_inline(running, tmp_path, monkeypatch):
    b = running.browser
    root = Path(d.CV_ROOT)
    root.mkdir()
    md = root / "maestro.md"
    md.write_text("# Synthetic master")
    pdf = root / "maestro.pdf"
    pdf.write_bytes(b"%PDF-synthetic master")
    datos.layout(pdf, style=d.CV_STYLE)
    token = b.csrf("/documentos?seccion=maestro")
    page = b.get("/documentos?seccion=maestro")[2]
    assert "maestro.md" in page and "maestro.pdf" in page and "Regenerar PDF" in page
    assert "Abrir PDF" in page and "Descargar PDF" in page and "ver=1" in page
    os.utime(pdf, (1, 1))
    assert "PDF desactualizado" in b.get("/documentos?seccion=maestro")[2]
    base = "/documentos/archivo?ruta=maestro.pdf"
    status, hdrs, _ = b.get(base + "&ver=1")
    assert status == 200 and hdrs["Content-Disposition"].startswith("inline")
    assert b.get(base)[1]["Content-Disposition"].startswith("attachment")
    calls = []
    monkeypatch.setattr(d, "regenerate_pdfs", lambda: calls.append("ran") or ["maestro.pdf"])
    assert b.post("/documentos/regenerar", {})[0] == 403
    status, hdrs, _ = b.post("/documentos/regenerar", {"csrf": token})
    assert status == 303 and hdrs["Location"] == "/documentos?seccion=maestro"
    assert calls == ["ran"]
    os.utime(md, (1, 1))
    page = b.get("/documentos?seccion=maestro")[2]
    assert "PDF regenerado: maestro.pdf" in page and "PDF desactualizado" not in page
    monkeypatch.setattr(d, "regenerate_pdfs",
                        lambda: (_ for _ in ()).throw(ValueError("No encontré Google Chrome")))
    b.post("/documentos/regenerar", {"csrf": token})
    assert "No encontré Google Chrome" in b.get("/documentos?seccion=maestro")[2]
