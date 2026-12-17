import json
from pathlib import Path
import sqlite3

import pytest

from tooling import applications as a, pipeline_db as db, triage
from tests.test_discover import env  # noqa: F401
from tests.test_triage import make_two_profiles


def row(env, folder=True):
    key = "https://fictional.example/fde"
    db.op_append([{"URL": key, "Company": "Fictional", "Title": "Senior Forward Deployed Engineer"}])
    con = sqlite3.connect(env.db)
    con.row_factory = sqlite3.Row
    r = dict(con.execute("SELECT * FROM opportunities WHERE key=?", (key,)).fetchone())
    con.close()
    r["folder"] = str(env.opps / "Fictional") if folder else ""
    Path(r["folder"] or env.opps).mkdir(parents=True, exist_ok=True)
    return r


def saved_row(env, r):
    with sqlite3.connect(env.db) as con:
        r["application_path"], = con.execute("SELECT application_path FROM opportunities WHERE key=?", (r["key"],)).fetchone()
    return r


def test_fde_uses_the_winning_profile_instead_of_title_fallback():
    title = "Senior Forward Deployed Engineer"
    result = triage.score_jd_multi("Forward deployed engineer: build LLM evaluation in Python.",
                                   title=title, profiles=make_two_profiles())
    assert result["profile"] == "ai-fde" and result["cv_variant"] == "AI-Builder"
    assert db.classify_variant(title) == "Data-GTM"  # old unscored discovery fallback
    assert db.classify_variant(title, "ai-transformation") == "AI-Change"
    assert db.classify_variant(title, "ai-deployment", profile={"cv_variant": "AI-Change"}) == "AI-Change"
    assert db.classify_variant(title, "ai-deployment", profile={"cv_variants": {"ai-deployment": "AI-Builder"}}) == "AI-Builder"
    assert db.classify_variant("Program Manager", "unknown", profile={}) == "Data-GTM"


def test_packet_copies_exact_variant_and_preserves_edits(env, tmp_path, monkeypatch):
    variants = tmp_path / "cv-variants"
    variants.mkdir()
    original = b"%PDF-synthetic-only\nNo real person."
    (variants / "AI-Builder.pdf").write_bytes(original)
    (variants / "Data-GTM.pdf").write_bytes(b"wrong variant")
    monkeypatch.setattr(a, "VARIANTS_DIR", variants)
    r = row(env)
    result = {"cv_variant": "AI-Builder", "profile": "ai-fde", "lane": "ai-deployment"}
    manifest = a.prepare(r, result, "2026-12-01")
    r = saved_row(env, r)
    assert a.attachment(r, "cv").read_bytes() == original
    assert manifest["profile"] == "ai-fde" and manifest["variant"] == "AI-Builder"
    note = a.attachment(r, "nota")
    assert "Senior Forward Deployed Engineer" in note.read_text()
    assert Path(a.COVER_TEMPLATE).read_text() in note.read_text()
    note.write_text("Synthetic human edit")
    a.attachment(r, "cv").write_bytes(b"edited synthetic CV")
    a.prepare(r, result, "2026-12-02")
    assert note.read_text() == "Synthetic human edit"
    assert a.attachment(r, "cv").read_bytes() == b"edited synthetic CV"
    assert (variants / "AI-Builder.pdf").read_bytes() == original
    a.attachment(r, "cv").unlink()
    a.prepare(r, result, "2026-12-03")
    assert a.attachment(r, "cv").read_bytes() == original


def test_missing_cv_is_explicit_and_can_be_added_later(env, tmp_path, monkeypatch):
    variants = tmp_path / "cv-variants"
    variants.mkdir()
    monkeypatch.setattr(a, "VARIANTS_DIR", variants)
    r = row(env, folder=False)
    result = {"cv_variant": "AI-Builder", "profile": "ai-fde", "lane": "ai-deployment"}
    assert not a.prepare(r, result, "2026-12-01")["cv"]
    r = saved_row(env, r)
    with pytest.raises(ValueError, match="todavía"):
        a.attachment(r, "cv")
    assert a.attachment(r, "nota").is_file()
    # App reload obtains the newly created opportunity folder from the map.
    r["folder"] = str(env.opps / db.load_fmap()[r["slug"]])
    (variants / "AI-Builder.md").write_text("Synthetic CV")
    assert a.prepare(r, result, "2026-12-02")["cv"] == "CV.md"


def test_official_link_uses_only_identity_or_jd_metadata(tmp_path):
    r = {"url": "https://www.linkedin.com/jobs/view/123/?login-token=synthetic"}
    assert a.official_url(r) == ""
    jd = tmp_path / "JD.md"
    jd.write_text("# Example\n\n- **URL:** https://jobs.fictional.example/123\n\n---\nVisit https://untrusted.example")
    assert a.official_url({**r, "jd_path": str(jd)}) == "https://jobs.fictional.example/123"
    jd.write_text("# Example\n\n---\nhttps://untrusted.example")
    assert a.official_url({**r, "jd_path": str(jd)}) == ""
    assert a.official_url({"url": "javascript:alert(1)"}) == ""
    assert a.official_url({"url": "https://name:password@fictional.example"}) == ""


def test_downloads_cannot_escape_the_private_packet(env, tmp_path, monkeypatch):
    monkeypatch.setattr(a, "VARIANTS_DIR", tmp_path / "absent")
    r = row(env)
    a.prepare(r, {"cv_variant": "AI-Builder"}, "2026-12-01")
    r = saved_row(env, r)
    folder, manifest = a.packet(r)
    manifest["cv"] = "../../outside.md"
    (folder / "packet.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="dentro"):
        a.attachment(r, "cv")
    with pytest.raises(ValueError):
        a.packet({**r, "application_path": str(tmp_path)})
    with pytest.raises(ValueError, match="otra postulación"):
        a.packet({**r, "key": "another"})


def test_daily_scoring_records_the_winner_and_preserves_manual_override(env):
    r = row(env)
    folder = Path(r["folder"])
    (folder / "JD.md").write_text("Forward deployed engineer: SQL, Python, LLM evaluation for a SaaS team.")
    Path(env.fmap).write_text(json.dumps({r["slug"]: folder.name}))
    triage.run_daily(make_two_profiles())
    with sqlite3.connect(env.db) as con:
        assert con.execute("SELECT cv_variant FROM opportunities").fetchone() == ("AI-Builder",)
    db.op_set_variant(r["url"], "AI-Change")
    triage.run_daily(make_two_profiles())
    with sqlite3.connect(env.db) as con:
        assert con.execute("SELECT cv_variant FROM opportunities").fetchone() == ("AI-Change",)


def test_packet_prepared_before_the_data_moved_opens_from_the_current_opportunities(env, tmp_path, monkeypatch):
    """Reported bug: application_path keeps the old checkout's absolute path after the data moves to «Mi búsqueda»."""
    monkeypatch.setattr(a, "VARIANTS_DIR", tmp_path / "absent")
    r = row(env)
    a.prepare(r, {"cv_variant": "AI-Builder"}, "2026-12-01")
    r = saved_row(env, r)
    current = Path(r["application_path"])
    old_root = tmp_path / "old-checkout" / "Opportunities"
    r["application_path"] = str(old_root / current.relative_to(env.opps))
    folder, manifest = a.packet(r)
    assert folder == current.resolve() and manifest["key"] == r["key"]
    assert a.attachment(r, "nota").is_file()


def test_unreadable_packet_warning_gives_the_reason_and_keeps_reprepare(env, tmp_path, monkeypatch):
    from tooling import flow_html
    monkeypatch.setattr(a, "VARIANTS_DIR", tmp_path / "absent")
    r = row(env)
    a.prepare(r, {"cv_variant": "AI-Builder"}, "2026-12-01")
    r = saved_row(env, r)
    r["status"] = "To Apply"
    r["application_path"] = str(tmp_path)
    html = flow_html.packet_html(r, {"recommendation": "APPLY"}, "tok")
    assert "No pude leer la carpeta preparada" in html
    assert "dentro de Opportunities" in html
    assert "Volver a preparar" in html
