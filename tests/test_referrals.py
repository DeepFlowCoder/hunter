import datetime as dt
import os

import pytest

from tooling import linkedin_connections, referrals


def _connections(contacts, entries=()):
    return linkedin_connections.Connections(contacts, entries)


def _ask(key, state, sent_on, fp="", confirmed_on=None):
    return {"key": key, "kind": "referral", "stage": "", "since": "", "state": state,
            "sent_on": sent_on, "confirmed_on": confirmed_on, "contact_fp": fp}


def _reminder(key, sent_on):
    return {"key": key, "kind": "referral_followup", "stage": "", "since": "", "state": "sent",
            "sent_on": sent_on, "confirmed_on": None, "contact_fp": None}


ROWS = [{"key": "k1", "company": "Example Co", "title": "Operations Manager", "status": "", "score": 80}]


def test_fingerprint_is_stable_normalized_and_name_free():
    fp = referrals.fingerprint("Ana Pérez", "Example Co")
    assert fp == referrals.fingerprint("ana  PEREZ", "example co, inc.")
    assert fp != referrals.fingerprint("Ana Pérez", "Other Co")
    assert fp != referrals.fingerprint("Luis Mora", "Example Co")
    assert len(fp) == 24 and "ana" not in fp and "perez" not in fp


def test_manual_list_is_optional_and_skips_incomplete_entries(tmp_path):
    assert referrals.load_manual(tmp_path / "absent.yaml") == []
    p = tmp_path / "contactos.yaml"
    p.write_text("- name: Ana Pérez\n  company: Example Co\n  position: Ops Lead\n"
                 "- name: ''\n  company: Dato incompleto\n- nope\n", encoding="utf-8")
    assert referrals.load_manual(p) == [
        {"name": "Ana Pérez", "company": "Example Co", "position": "Ops Lead", "manual": True}]


def test_csv_age_days(tmp_path):
    assert referrals.csv_age_days(tmp_path / "absent.csv") is None
    p = tmp_path / "Connections.csv"
    p.write_text("x", encoding="utf-8")
    old = dt.datetime(2026, 8, 1, 12, 0).timestamp()
    os.utime(p, (old, old))
    assert referrals.csv_age_days(p, today="2026-12-01") == 122
    assert referrals.csv_age_days(p, today="2026-08-01") == 0


def test_company_map_suggests_ranks_and_remembers_without_names():
    contacts = [{"name": "Luis Mora", "company": "Example Co", "position": "Talent Acquisition"},
                {"name": "Ana Pérez", "company": "Example Co", "position": "Operations Director"}]
    connections = _connections(contacts, [{"company": "Example Co"}])
    fp = referrals.fingerprint("Ana Pérez", "Example Co")
    records = [_ask("otra-vacante", "confirmed", "2026-11-20", fp, confirmed_on="2026-11-25")]
    (entry,) = referrals.company_map(ROWS, connections, records, today="2026-12-01")

    assert entry["company"] == "Example Co"
    assert entry["suggested"]["name"] == "Ana Pérez"  # title overlap beats the recruiter
    assert entry["suggested"]["referred_before"] is True
    assert entry["suggested"]["asked_days_ago"] == 11
    assert entry["roles"][0]["asks"] == []  # the confirmed ask was for another vacancy
    assert referrals.next_step(entry) == "Pide la intro a Ana Pérez."


def test_next_step_tracks_the_open_roles_asks():
    connections = _connections([{"name": "Ana Pérez", "company": "Example Co", "position": "Ops"}],
                               [{"company": "Example Co"}])
    (entry,) = referrals.company_map(ROWS, connections, [_ask("k1", "sent", "2026-11-28")],
                                     today="2026-12-01")
    assert referrals.next_step(entry, "2026-12-01").startswith("Petición enviada el 28 nov 2026.")
    (entry,) = referrals.company_map(ROWS, connections,
                                     [_ask("k1", "confirmed", "2026-11-28", confirmed_on="2026-12-01")],
                                     today="2026-12-01")
    # the company's line covers each of its roles, related ones too, so it makes no claim about the threshold
    assert referrals.next_step(entry) == "Referencia confirmada: puedes postular con tu razón de una línea."


@pytest.mark.parametrize("today,line", [
    ("2026-12-01", "Petición enviada el 28 nov 2026. Si no responde, toca recordársela el 3 dic 2026."),
    ("2026-12-03", "Petición enviada el 28 nov 2026. Si no ha respondido, hoy toca recordársela."),
    ("2026-12-19", "Petición enviada el 28 nov 2026. Si no ha respondido, ya toca recordársela: "
                   "el plazo venció el 3 dic 2026."),
])
def test_a_waiting_ask_names_its_day_in_words_and_whether_its_reminder_is_due(today, line):
    (entry,) = referrals.company_map(ROWS, _connections([]), [_ask("k1", "sent", "2026-11-28")], today=today)
    assert referrals.next_step(entry, today) == line


def test_the_oldest_ask_not_yet_reminded_leads_and_a_reminded_one_says_so():
    rows = [*ROWS, {"key": "k2", "company": "Example Co", "title": "Program Lead", "status": "", "score": 70}]
    asks = [_ask("k1", "sent", "2026-11-10"), _ask("k2", "sent", "2026-11-28")]
    (entry,) = referrals.company_map(rows, _connections([]), asks, today="2026-12-01")
    assert referrals.next_step(entry, "2026-12-01") == ("Petición enviada el 10 nov 2026. Si no ha respondido, "
                                                        "ya toca recordársela: el plazo venció el 15 nov 2026.")
    (entry,) = referrals.company_map(rows, _connections([]), [*asks, _reminder("k1", "2026-11-16")], today="2026-12-01")
    assert referrals.next_step(entry, "2026-12-01") == ("Petición enviada el 28 nov 2026. Si no responde, "
                                                        "toca recordársela el 3 dic 2026.")
    both = [*asks, _reminder("k1", "2026-11-16"), _reminder("k2", "2026-12-04")]
    (entry,) = referrals.company_map(rows, _connections([]), both, today="2026-12-05")
    assert referrals.next_step(entry, "2026-12-05") == "Petición enviada el 28 nov 2026 y recordada el 4 dic 2026."


def test_manual_contacts_merge_and_dedupe_by_fingerprint():
    contacts = [{"name": "Ana Pérez", "company": "Example Co", "position": "Ops"}]
    connections = _connections(contacts, [{"company": "Example Co"}])
    manual = [{"name": "Ana Pérez", "company": "Example Co", "position": "Ops", "manual": True},
              {"name": "Sara Díaz", "company": "Example Co", "position": "Data Lead", "manual": True}]
    (entry,) = referrals.company_map(ROWS, connections, [], manual, today="2026-12-01")
    assert [c["name"] for c in entry["contacts"]] == ["Ana Pérez", "Sara Díaz"]


def test_companies_sort_best_score_first():
    rows = [{"key": "b", "company": "Beta", "title": "Role", "status": "", "score": 61},
            {"key": "a", "company": "Alpha", "title": "Role", "status": "", "score": 88}]
    entries = referrals.company_map(rows, _connections([]), [], today="2026-12-01")
    assert [e["company"] for e in entries] == ["Alpha", "Beta"]
    assert entries[0]["suggested"] is None
    assert "Sin contactos" in referrals.next_step(entries[0])
