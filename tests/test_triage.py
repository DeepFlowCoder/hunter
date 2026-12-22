import json
import re
import sqlite3

import pytest
import yaml

from tooling import triage


def make_profile():
    return {
        "aim": {"title_points": {
            "program manager": 25, "operations manager": 20, "project manager": 15}},
        "lanes": {
            "priority_order": ["spine", "next-step", "adjacent"],
            "definitions": {
                "spine": {"keywords": ["program manager", "continuous improvement"]},
                "next-step": {"keywords": ["director", "head of operations"]},
                "adjacent": {"keywords": ["customer success", "support"]},
            },
        },
        "geography": {
            "tier1_points": 15, "tier1": ["remote us", "mexico"],
            "tier2_points": 13, "tier2": ["latin america"],
            "relocation_ok": ["spain"],
        },
        "comp": {
            "band_min": 80000, "band_max": 140000, "hard_floor": 60000,
            "points": {"in_band": 15, "above_band": 12,
                       "below_band_above_floor": 6, "below_floor": 0, "not_disclosed": 10},
        },
        "seniority": {"points": {"senior": 10, "manager": 8, "lead": 9, "junior": 3}},
        "skills": {"max_points": 20,
                   "keywords": ["sql", "python", "lean", "six sigma", "stakeholder management"]},
        "sector": {"points": {"saas": 15, "fintech": 13, "staffing": 2}},
        "disqualifiers": ["customer service representative", "staffing agency"],
        "deltas": {
            "warm_path_bonus": 5, "adjacent_lane_cap": "CONSIDER",
            "brand_gate": "+8", "brands": ["acme", "stripe"],
        },
    }


GOOD_JD = ("We are hiring a Program Manager for our SaaS operations team. "
           "Senior role leading continuous improvement and Lean Six Sigma. "
           "Strong stakeholder management, SQL and Python required. "
           "Remote US position. Compensation: $120,000 - $130,000.")


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _row(url, *, company="Acme", title="PM", status="", rec="CONSIDER",
         score=30, lane="", notes="", date="", location=""):
    return {
        "Score": score, "Rec": rec, "Title": title, "Company": company,
        "Location": location, "Type": "", "URL": url, "Strengths": "", "Gaps": "",
        "Status": status, "Notes": notes, "Date": date, "Lane": lane,
    }


def _db_one(pipeline, sql, params=()):
    con = sqlite3.connect(pipeline.db)
    try:
        return con.execute(sql, params).fetchone()
    finally:
        con.close()


# ---- every dimension ----

def test_full_apply_sums_dimensions_to_100():
    r = triage.score_jd(GOOD_JD, company="Beta", title="Program Manager",
                        location="Remote US", profile=make_profile())

    assert r["fractions"] == {"title": 25.0, "seniority": 10.0, "geography": 15.0,
                              "comp": 15.0, "skills": 20.0, "sector": 15.0}
    assert r["base_score"] == 100.0
    assert r["final_score"] == 100.0
    assert r["recommendation"] == "APPLY"
    assert r["lane"] == "spine"
    assert r["disqualifiers"] == []


def test_title_dimension_picks_best_match():
    p = make_profile()
    assert triage.score_jd("Program Manager role", title="Program Manager", profile=p)["fractions"]["title"] == 25.0
    assert triage.score_jd("Operations Manager role", title="Operations Manager", profile=p)["fractions"]["title"] == 20.0
    assert triage.score_jd("Project Manager role", title="Project Manager", profile=p)["fractions"]["title"] == 15.0
    assert triage.score_jd("Some other role", title="Analyst", profile=p)["fractions"]["title"] == 0.0


def test_seniority_dimension():
    p = make_profile()
    assert triage.score_jd("Senior engineer", title="Engineer", profile=p)["fractions"]["seniority"] == 10.0
    assert triage.score_jd("Junior analyst", title="Analyst", profile=p)["fractions"]["seniority"] == 3.0


def test_geography_dimension_tiers_and_relocation():
    p = make_profile()
    assert triage.score_jd("role", location="Remote US", profile=p)["fractions"]["geography"] == 15.0
    assert triage.score_jd("role", location="Latin America remote", profile=p)["fractions"]["geography"] == 13.0
    assert triage.score_jd("role", location="Spain", profile=p)["fractions"]["geography"] == 13.0  # relocation default = tier2
    assert triage.score_jd("role", location="", profile=p)["fractions"]["geography"] == 0.0


@pytest.mark.parametrize("jd,expected", [
    ("No salary mentioned.", 10.0),        # not disclosed
    ("$120,000", 15.0),                    # in band
    ("$150,000", 12.0),                    # above band
    ("$70,000", 6.0),                      # below band, above floor
    ("$50,000", 0.0),                      # below floor
])
def test_comp_dimension(jd, expected):
    r = triage.score_jd(jd, profile=make_profile())
    assert r["fractions"]["comp"] == expected


def test_a_lone_minimum_scores_a_salary_without_a_range():
    p = make_profile()
    p["comp"].update(band_min=0, band_max=0, hard_floor=60000, currency="MXN")

    below = triage.score_jd("Salary: MXN 50,000 per year", profile=p)
    met = triage.score_jd("Salary: MXN 60,000 per year", profile=p)
    undisclosed = triage.score_jd("The employer does not publish compensation.", profile=p)

    assert below["fractions"]["comp"] == 0.0
    assert met["fractions"]["comp"] == 15.0
    assert undisclosed["fractions"]["comp"] == 10.0
    assert "below_floor" in below["evidence"]["comp"][0]
    assert "at_or_above_floor" in met["evidence"]["comp"][0]


def test_a_lone_minimum_does_not_compare_different_currencies():
    p = make_profile()
    p["comp"].update(band_min=0, band_max=0, hard_floor=600000, currency="MXN")

    foreign = triage.score_jd("Salary: USD 50,000 per year", profile=p)
    p["comp"].update(hard_floor=60000, currency="USD")
    same = triage.score_jd("Salary: USD 50,000 per year", profile=p)

    assert foreign["fractions"]["comp"] == 10.0
    assert "not comparable with the minimum" in foreign["evidence"]["comp"][0]
    assert same["fractions"]["comp"] == 0.0


@pytest.mark.parametrize("jd,floor,currency,expected", [
    ("Salary: $120,000 - $150,000 per year", 200000, "USD", 10.0),  # bare $: currency unstated
    ("Salary: MXN 45,000 per month", 600000, "MXN", 10.0),          # monthly: not annual, not converted
    ("Salary: USD 50 per hour", 100000, "USD", 15.0),               # 50 x 2080 = 104,000 per year
    ("Salary: USD 50 per hour", 110000, "USD", 0.0),
    ("Salary: USD 120,000 per year", 100000, "USD", 15.0),          # explicit currency and period
    ("Salary: MXN 45,000 per month plus annual bonus", 600000, "MXN", 10.0),  # monthly wins over «annual»
])
def test_a_lone_minimum_compares_only_explicit_annual_or_hourly_amounts(jd, floor, currency, expected):
    p = make_profile()
    p["comp"].update(band_min=0, band_max=0, hard_floor=floor, currency=currency)

    assert triage.score_jd(jd, profile=p)["fractions"]["comp"] == expected


def test_fit_filter_does_not_fail_a_role_paid_in_another_currency_or_monthly():
    p = make_profile()
    p["comp"].update(band_min=0, band_max=0, hard_floor=600000, currency="MXN")

    def salary(jd):
        return next(c for c in triage.filters(p, jd_text=jd) if c["name"] == "salary")["state"]

    assert salary("Salary: USD 120,000 per year") == "unknown"
    assert salary("Salary: MXN 45,000 per month") == "unknown"
    assert salary("Salary: MXN 900,000 per year") == "pass"
    assert salary("Salary: MXN 500,000 per year") == "fail"


def test_skills_dimension_is_proportional_coverage():
    p = make_profile()
    full = triage.score_jd("SQL, Python, Lean, Six Sigma, stakeholder management", profile=p)
    assert full["fractions"]["skills"] == 20.0
    partial = triage.score_jd("SQL, Python, Lean", profile=p)
    assert partial["fractions"]["skills"] == 12.0


def test_sector_dimension():
    p = make_profile()
    assert triage.score_jd("SaaS platform", profile=p)["fractions"]["sector"] == 15.0
    assert triage.score_jd("fintech startup", profile=p)["fractions"]["sector"] == 13.0


# ---- disqualifiers ----

def test_disqualifier_zeroes_everything():
    r = triage.score_jd("Customer service representative needed.", title="Rep", profile=make_profile())

    assert r["final_score"] == 0.0
    assert r["base_score"] == 0.0
    assert r["recommendation"] == "SKIP"
    assert r["lane"] == "skip"
    assert r["disqualifiers"] == ["customer service representative"]
    assert all(v == 0.0 for v in r["fractions"].values())


# ---- delta guards ----

def test_warm_bonus_never_resurrects_a_skip():
    jd = "Project manager role. SQL, Python, Lean. No salary."
    p = make_profile()
    cold = triage.score_jd(jd, title="Project Manager", profile=p)
    warm = triage.score_jd(jd, title="Project Manager", warm=True, profile=p)

    assert cold["base_score"] < 60
    assert cold["recommendation"] == "SKIP"
    assert warm["final_score"] == warm["base_score"]  # no points added
    assert warm["recommendation"] == "SKIP"
    assert all(d["points"] == 0 for d in warm["deltas"])


def test_warm_bonus_applies_when_base_at_least_60():
    jd = ("Program Manager, senior, SaaS. SQL, Python, Lean, Six Sigma, "
          "stakeholder management. No salary.")
    p = make_profile()
    r = triage.score_jd(jd, company="Beta", title="Program Manager",
                        warm=True, profile=p)

    assert 60 <= r["base_score"] <= 94  # stays clear of the 100 clamp
    assert r["final_score"] == r["base_score"] + 5
    assert any(d["name"] == "warm_path_bonus" and d["points"] == 5 for d in r["deltas"])


def test_adjacent_lane_caps_recommendation_at_consider():
    jd = ("Operations Manager in customer success and support. Senior SaaS role, "
          "Remote US. SQL, Python, Lean, Six Sigma, stakeholder management. $120,000.")
    r = triage.score_jd(jd, title="Operations Manager", location="Remote US",
                        company="Gamma", profile=make_profile())

    assert r["lane"] == "adjacent"
    assert r["final_score"] == 95.0
    assert r["recommendation"] == "CONSIDER"
    assert any(d["name"] == "adjacent_lane_cap" for d in r["deltas"])


def test_brand_gate_adds_points_when_company_in_brands_list():
    jd = "Program Manager, senior, SaaS. SQL, Python, Lean. No salary."
    p = make_profile()
    on = triage.score_jd(jd, title="Program Manager", company="Acme", profile=p)
    off = triage.score_jd(jd, title="Program Manager", company="Beta", profile=p)

    assert on["final_score"] == off["final_score"] + 8
    assert any(d["name"] == "brand_gate" and d["points"] == 8 for d in on["deltas"])
    assert not any(d["name"] == "brand_gate" for d in off["deltas"])


def test_brand_gate_off_when_brands_list_absent():
    jd = "Program Manager, senior, SaaS. SQL, Python, Lean. No salary."
    p = make_profile()
    del p["deltas"]["brands"]
    r = triage.score_jd(jd, title="Program Manager", company="Acme", profile=p)

    assert not any(d["name"] == "brand_gate" for d in r["deltas"])


# ---- lanes ----

def test_lane_tiebreak_spine_wins():
    r = triage.score_jd("Program Manager role reporting to the Director. SaaS.",
                        title="Program Manager", profile=make_profile())

    assert r["lane"] == "spine"


# ---- robustness ----

def test_empty_profile_does_not_crash():
    r = triage.score_jd("anything at all", title="Role", profile={})

    assert set(r["fractions"]) == {"title", "seniority", "geography", "comp", "skills", "sector"}
    assert r["recommendation"] == "SKIP"
    assert r["lane"] is None
    assert r["disqualifiers"] == []


def test_load_profile_missing_file_returns_empty_dict(tmp_path):
    assert triage.load_profile(str(tmp_path / "missing.yaml")) == {}


# ---- CLI JSON shape ----

def test_json_output_shape(tmp_path, capsys):
    p = make_profile()
    profile_path = tmp_path / "profile.yaml"
    profile_path.write_text(yaml.safe_dump(p), encoding="utf-8")
    jd_path = tmp_path / "JD.md"
    _write(jd_path, GOOD_JD)

    triage.main(["score", "--file", str(jd_path), "--profile", str(profile_path),
                 "--company", "Acme", "--title", "Program Manager",
                 "--location", "Remote US", "--json"])

    out = json.loads(capsys.readouterr().out)
    assert out["company"] == "Acme"
    assert out["title"] == "Program Manager"
    assert out["location"] == "Remote US"
    assert out["warm"] is False
    assert set(out["fractions"]) == {"title", "seniority", "geography", "comp", "skills", "sector"}
    assert out["recommendation"] == "APPLY"
    assert out["lane"] == "spine"
    assert "deltas" in out
    assert "evidence" in out
    assert out["final_score"] == 100.0


# ---- DB write path ----

def test_write_records_score_and_attaches_to_opportunity(pipeline, tmp_path):
    p = make_profile()
    profile_path = tmp_path / "profile.yaml"
    profile_path.write_text(yaml.safe_dump(p), encoding="utf-8")
    jd_path = tmp_path / "JD.md"
    _write(jd_path, GOOD_JD)

    pipeline.module.op_append([_row("https://a.example/job", company="Acme",
                                    title="Program Manager", score=0, rec="")])

    triage.main(["score", "--file", str(jd_path), "--attach-url", "https://a.example/job",
                 "--profile", str(profile_path), "--company", "Acme",
                 "--title", "Program Manager", "--location", "Remote US", "--write"])

    row = _db_one(pipeline, "SELECT url, rec, orig_score, f_title, f_skills FROM scores "
                            "WHERE url=?", ("https://a.example/job",))
    assert row == ("https://a.example/job", "APPLY", 100, 25.0, 20.0)
    opp = _db_one(pipeline, "SELECT rec, score, lane FROM opportunities WHERE url=?",
                  ("https://a.example/job",))
    assert opp == ("APPLY", 100, "spine")


# ---- daily loop ----

def test_daily_scores_rows_with_jd_and_lists_needs_jd(pipeline, tmp_path, monkeypatch):
    monkeypatch.setattr(triage, "OPPS_DIR", str(tmp_path / "Opportunities"))
    (tmp_path / "opp_folder_map.json").write_text(
        json.dumps({"acme-program-manager": "Acme_Program_Manager"}), encoding="utf-8")
    _write(tmp_path / "Opportunities" / "Acme_Program_Manager" / "JD.md", GOOD_JD)

    pipeline.module.op_append([
        _row("https://a.example/job", company="Acme", title="Program Manager", score=0, rec=""),
        _row("https://b.example/job", company="Beta", title="Ops Lead", score=0, rec=""),
    ])

    summary = triage.run_daily(make_profile(), n=10)

    assert len(summary["scored"]) == 1
    assert summary["scored"][0]["rec"] == "APPLY"
    assert len(summary["needs_jd"]) == 1
    assert summary["needs_jd"][0]["url"] == "https://b.example/job"
    assert summary["surfaced"] == 1

    opp = _db_one(pipeline, "SELECT rec, score, lane FROM opportunities WHERE url=?",
                  ("https://a.example/job",))
    assert opp == ("APPLY", 100, "spine")
    # the needs-JD row is untouched
    untouched = _db_one(pipeline, "SELECT rec, score FROM opportunities WHERE url=?",
                        ("https://b.example/job",))
    assert untouched == ("", 0)


def test_daily_is_idempotent(pipeline, tmp_path, monkeypatch):
    monkeypatch.setattr(triage, "OPPS_DIR", str(tmp_path / "Opportunities"))
    (tmp_path / "opp_folder_map.json").write_text(
        json.dumps({"acme-program-manager": "Acme_Program_Manager"}), encoding="utf-8")
    _write(tmp_path / "Opportunities" / "Acme_Program_Manager" / "JD.md", GOOD_JD)

    pipeline.module.op_append([
        _row("https://a.example/job", company="Acme", title="Program Manager", score=0, rec=""),
    ])

    first = triage.run_daily(make_profile(), n=10)
    second = triage.run_daily(make_profile(), n=10)

    assert first["scored"][0]["rec"] == "APPLY"
    assert second["scored"][0]["rec"] == "APPLY"
    # no duplicate score rows, and no re-surfacing of an already-surfaced row
    assert _db_one(pipeline, "SELECT COUNT(*) FROM scores") == (1,)
    assert second["surfaced"] == 0


# ---- grouped skills vocabulary ----

def make_grouped_profile():
    p = make_profile()
    p["skills"] = {"max_points": 20, "groups": {
        "consulting": ["stakeholder management", "change management"],
        "marketplace": ["marketplace", "pricing"],
        "ai_building": ["llm", "ai agents"],
    }}
    return p


def test_skills_groups_blend_reaches_full_marks():
    jd = "stakeholder management, change management, marketplace, pricing, llm, ai agents"
    r = triage.score_jd(jd, profile=make_grouped_profile())

    assert r["fractions"]["skills"] == 20.0
    assert any("group 'consulting': 2/2" in e for e in r["evidence"]["skills"])


def test_skills_groups_single_family_earns_only_its_share():
    jd = "llm and ai agents only"
    r = triage.score_jd(jd, profile=make_grouped_profile())

    assert r["fractions"]["skills"] == round(20.0 / 3, 2)


def test_skills_flat_keywords_still_supported():
    r = triage.score_jd("SQL, Python, Lean", profile=make_profile())
    assert r["fractions"]["skills"] == 12.0


# Profiles can hold the skills R and C (the CV reader offers them): each counts only the language itself, never a
# longer name it is one letter of.
@pytest.mark.parametrize("skill, jd", [
    ("R", "We lead R&D for the region."),
    ("R", "The R & D team owns the roadmap."),
    ("C", "You will advise C-level clients."),
    ("C", "Our platform is written in C++."),
    ("C", "Backend services in C# and .NET."),
    ("C", "Experience with Objective-C on iOS."),
    ("C", "Envía tu C.V. actualizado."),
    ("C", "Ejemplo Datos, S.A. de C.V."),
    ("C", "Despacho Fiscal, S.C."),
    ("C", "Escribirás código limpio."),
    ("R", "Send your résumé."),
])
def test_a_one_letter_skill_ignores_a_name_it_is_part_of(skill, jd):
    profile = {"skills": {"max_points": 20, "keywords": [skill]}}
    assert triage.score_jd(jd, profile=profile)["fractions"]["skills"] == 0.0


@pytest.mark.parametrize("skill, jd", [
    ("R", "Statistical modelling in R and Python."),
    ("R", "Tools: Python, R, SQL."),
    ("R", "Experience with R."),
    ("R", "R/Python for analysis."),
    ("R", "Python & R for analysis."),
    ("C", "Firmware in C/C++."),
    ("C", "Strong C (embedded) skills."),
    ("C", "Languages: C, Go."),
])
def test_a_one_letter_skill_counts_the_language(skill, jd):
    profile = {"skills": {"max_points": 20, "keywords": [skill]}}
    assert triage.score_jd(jd, profile=profile)["fractions"]["skills"] == 20.0


# ---- multi-profile scoring ----

def make_two_profiles():
    fde = make_profile()
    fde["name"] = "ai-fde"
    fde["aim"]["title_points"] = {"forward deployed": 25}
    sops = make_profile()
    sops["name"] = "program-strategy-ops"
    return [("ai-fde", fde), ("program-strategy-ops", sops)]


def test_multi_best_fit_wins_and_records_every_verdict():
    jd = "Program Manager, senior, SaaS. SQL, Python, Lean, Six Sigma, stakeholder management. No salary."
    r = triage.score_jd_multi(jd, title="Program Manager", profiles=make_two_profiles())

    assert r["profile"] == "program-strategy-ops"  # title match only exists there
    assert [ps["profile"] for ps in r["profile_scores"]] == ["ai-fde", "program-strategy-ops"]
    winner = next(ps for ps in r["profile_scores"] if ps["profile"] == r["profile"])
    assert winner["final_score"] == r["final_score"]
    assert winner["recommendation"] == r["recommendation"]


def test_multi_tie_breaks_to_earlier_profile():
    p1, p2 = make_profile(), make_profile()
    jd = "anything at all"
    r = triage.score_jd_multi(jd, title="Role", profiles=[("first", p1), ("second", p2)])

    assert r["profile_scores"][0]["final_score"] == r["profile_scores"][1]["final_score"]
    assert r["profile"] == "first"


def test_multi_disqualifier_in_one_profile_does_not_kill_the_other():
    fde, sops = make_profile(), make_profile()
    fde["disqualifiers"] = ["program manager"]
    jd = "Program Manager, senior, SaaS. SQL, Python, Lean. No salary."
    r = triage.score_jd_multi(jd, title="Program Manager",
                              profiles=[("ai-fde", fde), ("program-strategy-ops", sops)])

    assert r["profile"] == "program-strategy-ops"
    assert r["recommendation"] != "SKIP"
    assert r["profile_scores"][0]["final_score"] == 0.0


# ---- profile resolution ----

def test_resolve_profile_paths_prefers_profiles_dir_sorted(tmp_path, monkeypatch):
    profiles_dir = tmp_path / "data" / "profiles"
    monkeypatch.setattr(triage, "PROFILES_DIR", str(profiles_dir))
    monkeypatch.setattr(triage, "PRIVATE_PROFILE", str(tmp_path / "data" / "targeting_profile.yaml"))

    assert triage.resolve_profile_paths() == [triage.EXAMPLE_PROFILE]

    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "targeting_profile.yaml").write_text("{}", encoding="utf-8")
    assert triage.resolve_profile_paths() == [str(tmp_path / "data" / "targeting_profile.yaml")]

    profiles_dir.mkdir()
    (profiles_dir / "b-second.yaml").write_text(yaml.safe_dump({"name": "second"}), encoding="utf-8")
    (profiles_dir / "a-first.yaml").write_text(yaml.safe_dump({"name": "first"}), encoding="utf-8")
    (profiles_dir / "notes.txt").write_text("ignored", encoding="utf-8")

    assert triage.resolve_profile_paths() == [str(profiles_dir / "a-first.yaml"),
                                              str(profiles_dir / "b-second.yaml")]
    assert [n for n, _ in triage.load_profiles()] == ["first", "second"]
    assert triage.resolve_profile_paths("explicit.yaml") == ["explicit.yaml"]


def test_load_profiles_falls_back_to_file_stem(tmp_path):
    p = tmp_path / "unnamed.yaml"
    p.write_text(yaml.safe_dump({"aim": {}}), encoding="utf-8")
    assert triage.load_profiles(str(p)) == [("unnamed", {"aim": {}})]


# ---- daily with multiple profiles ----

def test_daily_records_the_winning_profile(pipeline, tmp_path, monkeypatch):
    monkeypatch.setattr(triage, "OPPS_DIR", str(tmp_path / "Opportunities"))
    (tmp_path / "opp_folder_map.json").write_text(
        json.dumps({"acme-program-manager": "Acme_Program_Manager"}), encoding="utf-8")
    _write(tmp_path / "Opportunities" / "Acme_Program_Manager" / "JD.md", GOOD_JD)

    pipeline.module.op_append([
        _row("https://a.example/job", company="Acme", title="Program Manager", score=0, rec=""),
    ])

    fde = make_profile()
    fde["aim"]["title_points"] = {"forward deployed": 25}
    summary = triage.run_daily([("ai-fde", fde), ("program-strategy-ops", make_profile())], n=10)

    row = summary["scored"][0]
    assert row["profile"] == "program-strategy-ops"
    assert row["result"]["profile_scores"][0]["profile"] == "ai-fde"
    assert row["rec"] == "APPLY"


@pytest.mark.parametrize("text, term", [
    ("email us", "ai"), ("ai-native", "ai"), ("xai ai", "ai"), ("aaa", "aa"), ("b aaa aa", "aa"),
    ("c++ and go", "c++"), ("c++x", "c++"), ("ai", "ai"), ("ai1", "ai"), ("é ai é", "ai"),
    ("strategy & operations", "strategy & operations"), ("", "ai"), ("program  manager", "program manager")])
def test_term_match_is_the_word_boundary_regex(text, term):
    """_has_term replaced a regex search with find + boundary checks; past one letter both must agree."""
    t = term.lower().strip()
    regex = bool(re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", text.lower()))
    assert triage._has_term(text.lower(), term) is regex


def test_comp_extraction_is_shared_across_profiles_but_never_mutable():
    jd = "Pay: USD 90,000 - USD 110,000 per year"
    first = triage._extract_comp(jd)
    first.append(1.0)  # a caller mutating its list must not change the next answer
    assert triage._extract_comp(jd) == [90000.0, 110000.0]
    assert triage._extract_comp("no salary here") is None
    assert triage._extract_comp("Rate: 40 Uſd per hour") == [83200.0]  # (?i) matches the long s


# The warm-route bonus counts only whole contact words, in Spanish and English.
@pytest.mark.parametrize("notes", [
    "referral from Ana", "Ana is a recruiter at the company", "Intro via Luis",
    "warm introduction by a friend", "Inbound message from the hiring manager",
    "Ana me presentó con el equipo", "Luis y Eva presentaron mi perfil",
    "Me recomendó un colega", "Candidato recomendado por Rosa",
    "Habló conmigo una reclutadora", "El reclutador me escribió",
])
def test_detect_warm_counts_whole_contact_words(notes):
    assert triage._detect_warm(notes)


@pytest.mark.parametrize("notes", [
    "Leí la introducción del puesto", "see the introductory section",
    "warmly worded posting", "presentaciones del equipo",
    "recomendaciones generales", "reclutadores", "", None,
])
def test_detect_warm_ignores_partial_words(notes):
    assert not triage._detect_warm(notes)
