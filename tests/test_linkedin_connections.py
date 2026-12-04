from pathlib import Path
import sqlite3

import pytest
import yaml

from tooling import app, discover, linkedin_connections as lc, triage
from tooling import app_core, cards_html
from tests.test_discover import TODAY, env, fake_client  # noqa: F401
from tests.test_triage import make_profile

FIXTURE = Path(__file__).parent / "fixtures" / "linkedin_connections.csv"
ENTRIES = [{"company": "Example Co", "aliases": ["Example México"]}]


def test_official_preamble_bom_crlf_quotes_duplicates_and_minimal_fields():
    text = "\ufeff" + FIXTURE.read_text().replace("\n", "\r\n")
    contacts = lc.parse_connections(text)
    assert len(contacts) == 3
    assert contacts[-1]["position"] == "Director, Operations"
    assert all(set(c) == {"name", "company", "position"} for c in contacts)
    assert "linkedin.com" not in str(contacts) and "example.invalid" not in str(contacts)


@pytest.mark.parametrize("text", ["", "First Name,Company\nFictional,Example",
                                  'First Name,Last Name,Company,Position\n"unclosed',
                                  "First Name,Last Name,Company,Position\nFictional,Alpha,Example"])
def test_bad_exports_fail_without_partial_contacts(text):
    with pytest.raises(ValueError, match="Connections.csv"):
        lc.parse_connections(text)


def test_empty_export_and_blank_names():
    assert lc.parse_connections("First Name,Last Name,Company,Position\n,,Example,Engineer\n") == []


def test_alias_normalization_ranking_and_no_substring_match():
    connections = lc.Connections(lc.parse_connections(FIXTURE.read_text()), ENTRIES)
    people = connections.for_role("EXAMPLE CO LTD", "Program Manager")
    assert [c["name"] for c in people] == ["Fictional Alpha", "Fictional Beta"]
    assert connections.for_role("Example México", "unrelated")[0]["name"] == "Fictional Beta"
    assert connections.for_role("Exam") == []
    assert connections.for_role("") == []
    assert connections.for_role(None, None) == []
    assert len(connections.for_role("Other Enterprise Inc.")) == 1


def test_ambiguous_alias_does_not_create_warm_path():
    entries = ENTRIES + [{"company": "Different Employer", "aliases": ["Example México"]}]
    connections = lc.Connections(lc.parse_connections(FIXTURE.read_text()), entries)
    assert connections.for_role("Example Co") == []
    assert connections.for_role("Different Employer") == []
    assert connections.for_role("Example México") == []


def test_missing_invalid_and_unreadable_export(tmp_path):
    assert lc.load(tmp_path / "absent").error == ""
    assert lc.load(tmp_path).error
    bad = tmp_path / "bad.csv"
    bad.write_bytes(b"\xff")
    assert lc.load(bad).error and lc.load(bad).count == 0


def test_daily_and_app_same_two_profile_bonus_and_private_contacts(env):
    Path(lc.CONNECTIONS_PATH).write_text(FIXTURE.read_text(), encoding="utf-8")
    targets = yaml.safe_load(Path(env.targets).read_text())
    targets[0]["aliases"] = ["Example México"]
    Path(env.targets).write_text(yaml.safe_dump(targets), encoding="utf-8")
    discover.run(env.targets, client=fake_client(), today=TODAY)
    other = make_profile()
    other["aim"] = {"title_points": {"unrelated": 25}}
    profiles = [("program", make_profile()), ("other", other)]
    daily = triage.run_daily(profiles, targets_path=env.targets)
    today, _ = app_core.queues(profiles, env.targets)
    assert any(r["company"] == "Example Co" for r in today)
    for row in today:
        result = next(r["result"] for r in daily["scored"] if r["key"] == row["key"])
        assert row["result"] == result
        assert len(result["profile_scores"]) == 2
        if row["company"] == "Example Co":
            assert row["contacts"][0]["name"] == "Fictional Alpha"
            assert any(d["name"] == "warm_path_bonus" and d["points"] == 5 for d in result["deltas"])
        else:
            assert not any(d["name"] == "warm_path_bonus" for d in result["deltas"])
    rejected = next(r for r in daily["scored"] if r["title"] == "Customer Service Representative")
    assert rejected["rec"] == "SKIP" and rejected["result"]["disqualifiers"]
    assert "Fictional" not in str(daily)
    with sqlite3.connect(f"file:{env.db}?mode=ro", uri=True) as con:
        assert "Fictional" not in "\n".join(con.iterdump())
    # Removing the private export removes the bonus on the next scoring run.
    Path(lc.CONNECTIONS_PATH).unlink()
    without = triage.run_daily(profiles, targets_path=env.targets)
    assert all(not any(d["name"] == "warm_path_bonus" for d in r["result"]["deltas"])
               for r in without["scored"])


def test_contact_cannot_lift_low_base_score(tmp_path):
    jd = tmp_path / "JD.md"
    jd.write_text("Unrelated position")
    row = {"jd_path": str(jd), "contacts": [{"name": "Fictional Alpha"}]}
    _, result = app_core.score_row(row, [("test", make_profile())])
    assert result["recommendation"] == "SKIP"
    assert next(d["points"] for d in result["deltas"] if d["name"] == "warm_path_bonus") == 0


def test_contact_html_escapes_names_and_suggested_ask():
    page = cards_html.contacts_html({"title": "<Role>", "company": "<Company>",
                              "contacts": [{"name": "<Fictional>", "position": "<Engineer>"}]})
    assert "<Fictional>" not in page and "&lt;Fictional&gt;" in page
    assert "&lt;Engineer&gt;" in page and "&lt;Role&gt;" in page
    assert "referir o poner en contacto" in page


def test_load_reuses_the_snapshot_until_the_export_or_targets_change(tmp_path):
    csv, targets = tmp_path / "Connections.csv", tmp_path / "targets.yaml"
    csv.write_text(FIXTURE.read_text())
    targets.write_text('- {company: "Example Co", aliases: ["Example México"]}\n')
    first = lc.load(str(csv), str(targets))
    assert lc.load(str(csv), str(targets)) is first  # parsed once per content
    csv.write_text(FIXTURE.read_text() + "Fictional,Delta,,,Example Co,Analyst,01 Jan 2025\n")
    grown = lc.load(str(csv), str(targets))
    assert grown is not first and grown.count == first.count + 1
    merged = len(grown.for_role("Example México"))
    targets.write_text('- {company: "Example Co", aliases: []}\n')
    assert len(lc.load(str(csv), str(targets)).for_role("Example México")) < merged  # alias gone
    csv.write_text("not an export")
    assert lc.load(str(csv), str(targets)).error and lc.load(str(csv), str(targets)).error
    csv.unlink()
    assert lc.load(str(csv), str(targets)).count == 0
