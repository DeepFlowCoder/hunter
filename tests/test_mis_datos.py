"""Mis datos fills [phone]-style markers in printed CVs only, and never reaches Claude.

Intent (user's words): "que no salgan los placeholders en el cv" and personal
data never leaves the Mac. Synthetic person and fake Chrome throughout.
"""
import os
from pathlib import Path

import pytest

from tooling import applications as a, datos, documents as d, drafting, prefill
from tests.test_discover import env, TODAY  # noqa: F401
from tests.test_document_pdfs import chrome  # noqa: F401
from tests.test_documents import prepared  # noqa: F401
from tests.test_drafting import drafted  # noqa: F401
from tests.test_applications import row as make_row, saved_row

PERSON = {"first_name": "Ana", "last_name": "Ficticia", "email": "ana@example.com", "phone": "+52 55 5555 0100",
          "city": "Ciudad de México", "linkedin": "https://www.linkedin.com/in/ana-ficticia",
          "github": "", "portfolio": ""}
HEADER = "# Ana Ficticia\n\nana@example.com • [phone] • https://www.linkedin.com/in/ana-ficticia\n\n- Built synthetic tools.\n"


def _prepare(env, header=HEADER):
    variants = Path(a.VARIANTS_DIR)
    variants.mkdir(parents=True, exist_ok=True)
    (variants / "AI-Builder.md").write_text(header)
    r = make_row(env)
    a.prepare(r, {"cv_variant": "AI-Builder"}, TODAY)
    return saved_row(env, r)


def _older(path):
    os.utime(path, (1, 1))


def test_fill_replaces_markers_in_either_language_and_ignores_links():
    text = "[Teléfono] · [CORREO] · [phone](tel:1) · [city]"
    out, used, unknown = datos.fill(text, PERSON)
    assert out == "+52 55 5555 0100 · ana@example.com · [phone](tel:1) · Ciudad de México"
    assert used == {"phone": PERSON["phone"], "email": PERSON["email"], "city": PERSON["city"]} and unknown == []


def test_empty_value_drops_the_marker_and_one_separator():
    empty = {**PERSON, "phone": ""}
    assert datos.fill("a@x.com • [phone] • linkedin", empty)[0] == "a@x.com • linkedin"
    assert datos.fill("a@x.com • [phone]", empty)[0] == "a@x.com"
    assert datos.fill("[phone] • [email]", {**empty, "email": ""})[0] == ""
    assert datos.fill("Tel: [phone]", empty)[0] == "Tel:"


def test_unknown_marker_stays_and_is_reported_with_its_line():
    out, _, unknown = datos.fill("# Ana\n\nLed 3 teams [N]\n", PERSON)
    assert out == "# Ana\n\nLed 3 teams [N]\n" and unknown == [("N", 3)]


def test_name_marker_prefers_the_preferred_name():
    assert datos.fill("[nombre]", {**PERSON, "preferred_name": "Anita"})[0] == "Anita Ficticia"
    assert datos.fill("[name]", PERSON)[0] == "Ana Ficticia"


def test_printed_pdf_and_word_carry_the_phone_while_the_sources_keep_the_marker(chrome, env):
    prefill.save_data(PERSON)
    root = d.role_root(_prepare(env))
    pdf = (root / "CV" / "CV_Fictional_AI-Builder.pdf").read_bytes()
    assert b"+52 55 5555 0100" in pdf and b"[phone]" not in pdf
    assert "+52 55 5555 0100" in d.text(root / "CV" / "CV_Fictional_AI-Builder.docx")
    assert "[phone]" in (root / "CV" / "CV_Fictional_AI-Builder.md").read_text()
    assert "[phone]" in (Path(a.VARIANTS_DIR) / "AI-Builder.md").read_text()


def test_empty_phone_prints_a_cv_without_the_marker_or_its_bullet(chrome, env):
    prefill.save_data({**PERSON, "phone": ""})
    root = d.role_root(_prepare(env))
    pdf = (root / "CV" / "CV_Fictional_AI-Builder.pdf").read_bytes()
    assert b"ana@example.com \xe2\x80\xa2 https://www.linkedin.com" in pdf and b"[phone]" not in pdf


def test_new_phone_marks_the_pdf_out_of_date_and_reprints_only_that_one(chrome, env):
    prefill.save_data(PERSON)
    r = _prepare(env)
    root = d.role_root(r)
    cv = root / "CV" / "CV_Fictional_AI-Builder.pdf"
    note = root / "CoverLetter_Fictional.md"
    note.write_text("# Carta\n\nSynthetic finished note.\n")
    d.ensure_pdfs(root)
    note_pdf = root / "CoverLetter_Fictional.pdf"
    sent = root / "CV" / "CV_Fictional_AI-Builder_enviado.pdf"
    sent.write_bytes(b"%PDF-sent copy")
    (root / ".sent-documents.json").write_text('[{"path": "CV/CV_Fictional_AI-Builder_enviado.pdf", "kind": "cv"}]')
    assert d.current_pdf(root, "cv")["state"] == "listo"
    prefill.save_answer("¿Tienes experiencia con SQL?", "Synthetic yes.", "all", "text")
    assert d.current_pdf(root, "cv")["state"] == "listo" and not d.is_stale(cv)
    note_before = note_pdf.read_bytes()
    prefill.save_data({**PERSON, "phone": "+52 55 5555 0199"})
    assert d.current_pdf(root, "cv")["state"] == "desactualizado" and d.is_stale(cv)
    made, failed = d.reprint_changed()
    assert made == ["CV/CV_Fictional_AI-Builder.pdf"] and failed == []
    assert b"+52 55 5555 0199" in cv.read_bytes() and b"5555 0100" not in cv.read_bytes()
    assert note_pdf.read_bytes() == note_before and sent.read_bytes() == b"%PDF-sent copy"
    assert d.reprint_changed() == ([], []) and not d.is_stale(cv)


def test_regenerate_and_reprint_cover_the_master_and_variant_pdfs(chrome):
    cv = Path(d.CV_ROOT)
    (cv / "variantes").mkdir(parents=True)
    (cv / "maestro.md").write_text("# Ana\n\n[phone] • [email]\n")
    (cv / "variantes" / "X.md").write_text("# Ana X\n\nNo markers here.\n")
    prefill.save_data(PERSON)
    assert d.regenerate_pdfs() == ["maestro.pdf", "variantes/X.pdf"]
    assert b"+52 55 5555 0100" in (cv / "maestro.pdf").read_bytes() and d.stale_pdfs() == []
    prefill.save_data({**PERSON, "phone": ""})
    assert d.stale_pdfs() == ["maestro.pdf"]
    assert d.reprint_changed() == (["maestro.pdf"], [])
    assert b"5555 0100" not in (cv / "maestro.pdf").read_bytes()


def test_scan_lists_each_marker_with_its_value_state_and_unknown_ones():
    cv = Path(d.CV_ROOT)
    cv.mkdir(parents=True)
    (cv / "maestro.md").write_text("# Ana\n\n[phone] • [email]\n\nLed [N] teams\n")
    rows = datos.scan(cv, {**PERSON, "phone": ""})
    assert rows == [{"file": "maestro.md", "unknown": [("N", 5)],
                     "known": [{"key": "phone", "label": "teléfono", "filled": False},
                               {"key": "email", "label": "email", "filled": True}]}]


def test_claude_context_carries_markers_not_contact_data(drafted):
    _, row, result = drafted
    prefill.save_data(PERSON)
    master = Path(drafting.master_path())
    master.write_text(master.read_text() + "ana@example.com • +52 55 5555 0100 • https://www.linkedin.com/in/ana-ficticia\n")
    (Path(a.VARIANTS_DIR) / "AI-Builder.md").write_text(HEADER)
    text = drafting.context(row, result, "application")[0]
    for value in ("Ana Ficticia", "ana@example.com", "+52 55 5555 0100", "linkedin.com/in/ana-ficticia"):
        assert value not in text
    assert "[name]" in text and "[email]" in text and "[phone]" in text and "[linkedin]" in text
    assert "Ciudad de México" not in text  # not in this CV; the city is deliberately never masked
    assert datos.mask("Led teams in Ciudad de México", PERSON) == "Led teams in Ciudad de México"
