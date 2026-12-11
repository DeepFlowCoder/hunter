"""CV print format: its own stylesheet, a 2-page fit by stepping the body size, page counts and the
out-of-date flag for PDFs printed with the old format. Synthetic CVs only."""
import json
import os
from pathlib import Path
import re
import sys

import pytest

from tooling import datos, documents as d
from tests.cv_synthetic import synthetic_cv, words
from tests.test_discover import env, TODAY  # noqa: F401
from tests.test_documents import prepared  # noqa: F401
from tests.test_app import running  # noqa: F401

FIXTURES = Path(__file__).parent / "fixtures" / "cv"
REAL_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

# Stands in for Chrome with a CV of FAKE_MM_AT_10PT millimetres of text at 10 pt, growing in
# proportion to the body size: it writes a page tree whose count is that height over the printable
# height of the @page (Letter, or the tall page the overflow probe asks for).
FAKE_CHROME = f"""#!{sys.executable}
import math, os, re, sys, urllib.parse
out = next(a.split("=", 1)[1] for a in sys.argv if a.startswith("--print-to-pdf="))
html = open(urllib.parse.unquote(sys.argv[-1].replace("file://", ""))).read()
pt = float(re.search(r"font-size:([\\d.]+)pt", html).group(1)) if "font-size:" in html else 10
tall = re.search(r"size:215.9mm ([\\d.]+)mm", html)
usable = float(tall.group(1)) - 25.4 if tall else 253.99
mm = float(os.environ["FAKE_MM_AT_10PT"]) * pt / 10
pages = max(1, math.ceil(mm / usable - 1e-9))
tree = b"" if os.environ.get("FAKE_NO_COUNT") else b"<< /Type /Pages /Count %d /Kids [ 1 0 R ] >>\\n" % pages
open(out, "wb").write(b"%PDF-fake\\n" + tree + html.encode() + b"\\n%%EOF\\n")
"""


@pytest.fixture
def fake(tmp_path, monkeypatch):
    path = tmp_path / "fake-chrome"
    path.write_text(FAKE_CHROME)
    path.chmod(0o755)
    monkeypatch.setattr(d, "CHROMES", (str(path),))

    def with_height(mm):
        monkeypatch.setenv("FAKE_MM_AT_10PT", str(mm))
    return with_height


@pytest.fixture
def real_chrome(monkeypatch):
    if not os.path.isfile(REAL_CHROME):
        pytest.skip("Google Chrome is not installed")
    monkeypatch.setattr(d, "CHROMES", (REAL_CHROME,))


# --- page counting: read offline from committed real-Chrome PDFs ---
@pytest.mark.parametrize("pages", [1, 2, 3])
def test_pages_are_read_from_a_real_chrome_pdf(pages):
    assert d.pdf_pages((FIXTURES / f"synthetic-{pages}-pages.pdf").read_bytes()) == pages


def test_a_pdf_without_a_readable_page_tree_has_no_count():
    assert d.pdf_pages(b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\n%%EOF") is None


# --- the fit: "step body size 10 -> 9.5 -> 9.25 -> 9pt until it fits (2)" ---
def _print(tmp_path, text="# Synthetic CV\n\n## Experience\n\n- Built tools.\n", **kw):
    target = tmp_path / "cv.pdf"
    d.render_pdf(text, target, data={}, kind="cv", **kw)
    return target, datos.stamped(target)


def test_a_cv_that_fits_prints_once_at_the_largest_size(tmp_path, fake):
    fake(500)  # 2 pages of 254 mm
    target, stamp = _print(tmp_path)
    assert (stamp["pt"], stamp["pages"], stamp["overflow"]) == (10, 2, 0)
    assert b"font-size:10pt" in target.read_bytes()


def test_the_body_size_steps_down_until_the_pages_fit(tmp_path, fake):
    fake(540)  # 10 pt: 3 pages; 9.5 pt: 513 mm, 3 pages; 9.25 pt: 499 mm, 2 pages
    _, stamp = _print(tmp_path)
    assert (stamp["pt"], stamp["pages"], stamp["overflow"]) == (9.25, 2, 0)


def test_at_nine_points_it_keeps_the_print_and_reports_the_overflow_in_lines(tmp_path, fake):
    fake(700)  # 9 pt: 630 mm; 508 mm fit in 2 pages; one 9 pt line is 9 * 1.25 pt = 3.97 mm
    target, stamp = _print(tmp_path)
    assert (stamp["pt"], stamp["pages"]) == (9, 3)
    assert 29 <= stamp["overflow"] <= 33  # (630 - 508) / 3.97 = 30.7, bisected to a few mm
    assert b"font-size:9pt" in target.read_bytes() and b"215.9mm" not in target.read_bytes()


def test_a_printer_whose_pages_cannot_be_counted_prints_once_and_claims_nothing(tmp_path, fake, monkeypatch):
    fake(900)
    monkeypatch.setenv("FAKE_NO_COUNT", "1")
    _, stamp = _print(tmp_path)
    assert stamp["pt"] == 10 and stamp["pages"] is None and stamp["overflow"] == 0


def test_cover_notes_and_prep_keep_their_own_stylesheet(tmp_path, fake):
    fake(100)
    note = tmp_path / "note.pdf"
    d.render_pdf("# Note\n\nSynthetic.", note, data={})
    cv, _ = _print(tmp_path)
    assert b"margin:16mm 17mm" in note.read_bytes() and b"margin:12.7mm 13mm" not in note.read_bytes()
    assert b"margin:12.7mm 13mm" in cv.read_bytes() and datos.stamped(note) == {}


# --- real Chrome: the done criteria measured on synthetic text ---
def test_a_cv_the_size_of_the_reference_prints_in_two_letter_pages(tmp_path, real_chrome):
    text = synthetic_cv(roles=6, bullets=4, words=40, skills=7)
    assert 1300 <= words(text) <= 1500  # the reference is ~1,430 words
    target, stamp = _print(tmp_path, text)
    assert stamp["pages"] == 2 and stamp["overflow"] == 0
    assert d.pdf_pages(target.read_bytes()) == 2
    assert re.search(rb"/MediaBox\s*\[\s*0\s+0\s+612\s+792", target.read_bytes())  # Letter


def test_a_2500_word_cv_prints_at_nine_points_and_reports_what_overflows(tmp_path, real_chrome):
    text = synthetic_cv(roles=10, bullets=5, words=42, skills=8)
    assert 2400 <= words(text) <= 2800
    target, stamp = _print(tmp_path, text)
    assert stamp["pt"] == 9 and stamp["pages"] >= 3 and stamp["overflow"] > 20
    assert d.pdf_pages(target.read_bytes()) == stamp["pages"]


# --- markup: reference look needs the headline, contact lines and dates line to be marked ---
def test_the_cv_page_marks_headline_contact_dates_and_the_first_heading():
    page = d._md_to_html(synthetic_cv(roles=1), "x", d._cv_css(10), True)
    assert "<p class=headline>Operator and builder" in page
    assert page.count("<p class=contact>") == 2
    assert re.search(r"<h3>Role 0 — Company 0</h3><p class=meta>Sample City, Country \| Jan 2010", page)
    assert page.count("<h2 class=first>") == 1 and "<h2>Skills</h2>" in page
    assert "<p class=headline" not in d._md_to_html(synthetic_cv(roles=1))  # not a CV: no marks


def test_the_stylesheet_has_square_bullets_and_keeps_role_header_dates_and_first_bullet_together():
    css = d._cv_css(9.25)
    assert "list-style:square" in css and "font-size:9.25pt" in css
    assert "h3{" in css and "break-after:avoid" in css.split("h3{")[1].split("}")[0]
    assert "p.meta" in css and "p.meta+ul>li:first-child{break-before:avoid}" in css
    assert "size:Letter;margin:12.7mm 13mm" in css


# --- out of date: "CV PDFs printed with the old stylesheet show out of date ... sent copies never" ---
def _old_print(pdf, md):
    pdf.write_bytes(b"%PDF-old look\n%%EOF\n")
    datos.layout(pdf, pt=10.5)  # a stamp without a style version: printed before the CV format
    os.utime(md, (1, 1))
    os.utime(pdf, (2, 2))


def test_maestro_pdf_printed_with_the_old_format_is_out_of_date_until_regenerated(tmp_path, fake, monkeypatch):
    fake(480)
    root = tmp_path / "cv"
    monkeypatch.setattr(d, "CV_ROOT", root)
    root.mkdir()
    (root / "maestro.md").write_text("# Synthetic master\n\n## Experience\n\n- Built tools.\n")
    _old_print(root / "maestro.pdf", root / "maestro.md")
    assert d.stale_pdfs() == ["maestro.pdf"] and d.old_style(root / "maestro.pdf")
    assert d.regenerate_pdfs() == ["maestro.pdf"]
    assert d.stale_pdfs() == [] and d.layout(root / "maestro.pdf") == {"pages": 2, "pt": 10, "overflow": 0, "target": 2}


def test_a_role_cv_printed_with_the_old_format_reprints_but_a_sent_copy_never(prepared, fake):
    fake(480)
    _, r, _ = prepared
    root = d.role_root(r)
    d.ensure_pdfs(root)
    pdf = root / "CV" / "CV_Fictional_AI-Builder.pdf"
    assert d.current_pdf(root, "cv")["state"] == "listo" and d.current_pdf(root, "cv")["layout"]["pages"] == 2
    sent = root / "CV" / "CV_Fictional_AI-Builder_enviado.pdf"
    sent.write_bytes(b"%PDF-sent as it was")
    (root / ".sent-documents.json").write_text(json.dumps([{"path": "CV/CV_Fictional_AI-Builder_enviado.pdf", "kind": "cv"}]))
    stamp = json.loads((root / "CV" / datos.STAMPS).read_text())
    stamp[pdf.name].pop("style")
    (root / "CV" / datos.STAMPS).write_text(json.dumps(stamp))
    entry = d.current_pdf(root, "cv")
    assert entry["state"] == "desactualizado" and entry["style"] is True
    assert d.ensure_pdfs(root)[0] == ["CV/CV_Fictional_AI-Builder.pdf"]
    assert d.current_pdf(root, "cv")["state"] == "listo"
    assert sent.read_bytes() == b"%PDF-sent as it was"


def test_cover_notes_are_not_marked_out_of_date_for_lacking_a_cv_style(prepared, fake):
    fake(100)
    _, r, _ = prepared
    root = d.role_root(r)
    note = root / "CoverLetter_Fictional.md"
    note.write_text("# Carta\n\nSynthetic finished note.\n")
    d.ensure_pdfs(root)
    assert {e["pdf"]: e["state"] for e in d.role_pdfs(root)}["CoverLetter_Fictional.pdf"] == "listo"


def test_recording_the_values_a_pdf_printed_keeps_how_it_was_laid_out(tmp_path):
    pdf = tmp_path / "cv.pdf"
    datos.layout(pdf, style=d.CV_STYLE, pt=9, pages=3, overflow=5)
    datos.record(pdf, "fingerprint", "docxsha")
    assert datos.stamped(pdf) == {"fp": "fingerprint", "docx": "docxsha", "style": d.CV_STYLE, "pt": 9, "pages": 3, "overflow": 5}
    datos.record(pdf, None)  # no markers: the values go, the layout stays
    assert datos.stamped(pdf) == {"style": d.CV_STYLE, "pt": 9, "pages": 3, "overflow": 5}


# --- screens ---
def test_documentos_shows_pages_and_overflow_and_the_old_format(running, tmp_path, monkeypatch):
    b = running.browser
    root = Path(d.CV_ROOT)
    root.mkdir()
    (root / "maestro.md").write_text("# Synthetic master")
    pdf = root / "maestro.pdf"
    pdf.write_bytes(b"%PDF-synthetic master")
    os.utime(root / "maestro.md", (1, 1))
    datos.layout(pdf, style=d.CV_STYLE, pt=9.25, pages=2, overflow=0)
    assert "2 páginas · letra de 9.25 pt" in b.get("/documentos?seccion=maestro")[2]
    datos.layout(pdf, style=d.CV_STYLE, pt=9, pages=3, overflow=14)
    page = b.get("/documentos?seccion=maestro")[2]
    assert "3 páginas a 9 pt: sobran unas 14 líneas sobre las 2 páginas meta" in page
    datos.layout(pdf, style=0)
    page = b.get("/documentos?seccion=maestro")[2]
    assert "formato anterior del CV" in page
