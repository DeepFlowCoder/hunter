"""Hunter sends under a permission: the permit, every condition of `may_send`, the attempt written before the press,
the daily cap and the unlock of a system.

Intent (the approved plan for sending with permission, and STRATEGY.md's «Nothing goes out unless the person sends it or permits that one send»):
a permission covers one send for one role, lapses after 24 hours, is removed with one click until the instant of
sending and is bound to what the person saw; Hunter sends only when code checks that every condition holds, leaves the
role ready for the person's click with one line saying why otherwise, never retries an attempt, and a system earns
sending only from the person's own applications in which they corrected no field.
"""
import datetime as dt
import json

import pytest

from tooling import envio_auto as ea

KEY = "https://job-boards.greenhouse.io/exampleco/jobs/4001001"
NOW = dt.datetime(2026, 12, 27, 10, 0).timestamp()
DAY = 24 * 3600
CASE = ea.case_hashes(b"%PDF-1.4 cv of Ana", "A note the person approved.", {"answers": [{"question": "Pais", "answer": "Mexico"}]})
READY = {"state": "ready", "reason": "", "touched": False, "forbids": False, "drift": 0, "prefilled": 0}
# sha-256 of the literal inputs above, computed outside this code (the answers one is the compact JSON with sorted keys).
CASE_EXPECTED = {"cv": "0d2eb77988c20c63ccd16484e10477d4e9f363e81e5aa857a7e0c7afa3f8d1a5",
                 "note": "68125c67d2a9edb35769b5790cf6da6374fc124b42b6a5dc87274bc6eca34879",
                 "answers": "44897693fa4b34bad6950a41de02eab96cf3d8ad8129703c6b1a51ea3f39b1a2"}
SENT = [{"label": "Email", "type": "email", "value": "ana@example.com"}, {"label": "CV", "type": "file", "value": "cv.pdf|18"}]


@pytest.fixture(autouse=True)
def private_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(ea, "DIR", tmp_path / "envio")


def sent_by_person(key, system, changed, at):
    """One application the person sent: noted at their click, counted once a later page says it arrived."""
    ea.record_application(key, system, "persona", changed, at, load="form")
    assert ea.confirm_application(key, "thanks", at + 1) is True


def earn(system="greenhouse", other="lever", mine=10, total=20, tag=""):
    """The person's own confirmed applications: `mine` on `system`, the rest of `total` on `other`, none corrected."""
    for n in range(total - mine):
        sent_by_person(f"https://jobs.lever.co/samplecorp/{tag}{n}", other, 0, NOW - 5000 + n)
    for n in range(mine):
        sent_by_person(f"{KEY}{tag}{n}", system, 0, NOW - 3000 + n)


def ask(**changes):
    args = dict(key=KEY, row={"status": "To Apply"}, system="greenhouse", own_page=True, gate_ok=True, case=CASE,
                reading=READY, left=[], now=NOW)
    args.update(changes)
    return ea.may_send(**args)


def test_the_case_hash_changes_with_the_pdf_the_note_or_any_answer():
    assert CASE == CASE_EXPECTED
    assert ea.case_hashes(b"%PDF-1.4 cv of Ana v2", "A note the person approved.", {"answers": [{"question": "Pais", "answer": "Mexico"}]}) != CASE
    assert ea.case_hashes(b"%PDF-1.4 cv of Ana", "Another note.", {"answers": [{"question": "Pais", "answer": "Mexico"}]}) != CASE
    assert ea.case_hashes(b"%PDF-1.4 cv of Ana", "A note the person approved.", {"answers": [{"question": "Pais", "answer": "Chile"}]}) != CASE


def test_a_permit_lasts_24_hours_for_one_role_and_one_click_removes_it():
    ea.grant(KEY, CASE, NOW)
    assert ea.live(KEY, NOW + DAY - 1)["case"] == CASE
    assert ea.live(KEY, NOW + DAY) is None
    assert ea.live("https://jobs.lever.co/samplecorp/other", NOW) is None  # a permit names its role: no other role has it
    assert ea.revoke(KEY) is True and ea.live(KEY, NOW) is None
    assert ea.revoke(KEY) is False


def test_the_attempt_is_written_before_the_press_spends_the_permit_and_is_never_repeated():
    ea.grant(KEY, CASE, NOW)
    attempt = ea.begin_attempt(KEY, load="load-1", system="greenhouse", url=KEY + "/apply", now=NOW)
    assert json.loads((ea.DIR / "intentos.json").read_text())[0]["id"] == attempt["id"]  # on disk before any outcome
    assert attempt["outcome"] is None and ea.outcome_of(attempt) == "desconocida"
    assert ea.live(KEY, NOW) is None  # single use
    with pytest.raises(ValueError, match="permiso"):
        ea.begin_attempt(KEY, load="load-2", system="greenhouse", url=KEY, now=NOW)
    with pytest.raises(ValueError, match="no lo repite"):
        ea.grant(KEY, CASE, NOW + 5)  # an earlier attempt means no new permission, whatever its outcome
    assert ea.finish(attempt["id"], "rechazada", NOW + 9)["outcome"] == "rechazada"
    assert ea.finish(attempt["id"], "confirmada", NOW + 10) is None  # the first outcome stands
    assert ea.attempt_of(KEY)["outcome"] == "rechazada"
    with pytest.raises(ValueError):
        ea.finish(attempt["id"], "enviada")


def test_a_permit_that_lapsed_starts_no_attempt():
    ea.grant(KEY, CASE, NOW)
    with pytest.raises(ValueError, match="permiso"):
        ea.begin_attempt(KEY, load="l", system="greenhouse", url=KEY, now=NOW + DAY)
    assert ea.attempts() == []


def test_a_system_unlocks_with_10_applications_on_it_and_20_overall_without_a_corrected_field():
    earn(mine=9, total=20)
    assert not ea.unlocked("greenhouse") and ea.unlock_progress("greenhouse") == (9, 20)
    sent_by_person(KEY + "x", "greenhouse", 0, NOW)
    assert ea.unlocked("greenhouse")
    assert ea.unlock_progress("greenhouse") == (10, 21)


def test_20_overall_are_needed_even_when_the_system_has_10():
    earn(mine=10, total=19)
    assert ea.unlock_progress("greenhouse") == (10, 19) and not ea.unlocked("greenhouse")


def test_a_corrected_field_or_an_unmeasured_application_ends_the_run_and_hunters_own_send_is_ignored():
    earn()
    assert ea.unlocked("greenhouse")
    sent_by_person("https://jobs.lever.co/samplecorp/z", "lever", 1, NOW)  # one field corrected, elsewhere
    assert not ea.unlocked("greenhouse") and ea.unlock_progress("greenhouse")[1] == 0
    earn(tag="b")
    ea.record_application("https://jobs.ashbyhq.com/demoorg/1", "ashby", "hunter", 0, NOW + 1)
    ea.confirm_application("https://jobs.ashbyhq.com/demoorg/1", "thanks", NOW + 2)
    assert ea.unlocked("greenhouse")  # what Hunter sent proves nothing about the person's corrections: it neither adds nor erases
    earn(tag="c")
    sent_by_person("https://jobs.ashbyhq.com/demoorg/2", "ashby", None, NOW + 2)
    assert not ea.unlocked("greenhouse")


def test_an_old_correction_does_not_count_once_20_clean_applications_follow_it():
    sent_by_person("https://jobs.lever.co/samplecorp/old", "lever", 3, NOW - 9000)
    earn()
    assert ea.unlocked("greenhouse")


def test_a_click_the_site_never_confirmed_earns_nothing_and_the_same_page_cannot_confirm_it():
    earn(mine=9, total=20)
    ea.record_application(KEY + "x", "greenhouse", "persona", 0, NOW, load="form")
    assert not ea.unlocked("greenhouse")  # clicked, but no page said it arrived
    assert ea.confirm_application(KEY + "x", "form", NOW + 1) is False  # the form's own load is not the confirmation
    assert ea.confirm_application(KEY + "x", "thanks", NOW + 3601) is False  # nor one an hour later
    assert ea.confirm_application(KEY + "x", "thanks", NOW + 60) is True and ea.unlocked("greenhouse")


def test_one_role_counts_once_whoever_records_it_last():
    ea.record_application(KEY, "greenhouse", "persona", 0, NOW)
    ea.record_application(KEY, "greenhouse", "persona", 2, NOW + 1)
    assert [x["changed"] for x in ea.registro()] == [2]
    with pytest.raises(ValueError):
        ea.record_application(KEY, "greenhouse", "bot", 0, NOW)


def test_every_condition_holds_and_hunter_may_send():
    earn()
    ea.grant(KEY, CASE, NOW)
    assert ask() == ("ok", "")


@pytest.mark.parametrize("change, code", [
    (dict(row={"status": "Applied"}), "estado"),
    (dict(gate_ok=False), "puntaje"),
    (dict(system="pagina"), "sistema"),
    (dict(own_page=False), "pagina"),
    (dict(left=["ia"]), "ia"),
    (dict(left=["sueldo", "consentimiento"]), "consentimiento"),
    (dict(reading={**READY, "state": "filling"}), "llenando"),
    (dict(reading={**READY, "state": "help", "reason": "captcha"}), "captcha"),
    (dict(reading={**READY, "state": "help", "reason": "password"}), "contrasena"),
    (dict(reading={**READY, "state": "help", "reason": "buttons"}), "botones"),
    (dict(reading={**READY, "state": "help", "reason": "forms"}), "ayuda"),
    (dict(reading={**READY, "state": "missing"}), "faltan"),
    (dict(reading={**READY, "state": "check"}), "corregir"),
    (dict(reading={**READY, "state": "step"}), "paso"),
    (dict(reading={**READY, "touched": True}), "tocada"),
    (dict(reading={"state": "ready", "reason": ""}), "tocada"),
    (dict(reading={**READY, "forbids": True}), "prohibido"),
    (dict(reading={**READY, "drift": 1}), "cambio"),
    (dict(reading={**READY, "prefilled": 2}), "cambio"),
    (dict(earlier=True), "intento_previo"),
    (dict(case={**CASE, "cv": "0" * 64}), "caso_cambio"),
    (dict(now=NOW + DAY), "sin_permiso"),
])
def test_each_failed_condition_sends_nothing_and_says_why_in_one_line(change, code):
    earn()
    ea.grant(KEY, CASE, NOW)
    got, line = ask(**change)
    assert got == code and line == ea.VERDICTS[code].format(cap=3, mine=10, need=10) and "\n" not in line


def test_a_rejected_ask_writes_nothing_and_spends_nothing():
    earn()
    ea.grant(KEY, CASE, NOW)
    before = {n: (ea.DIR / n).read_bytes() for n in ("permisos.json", "registro.json")}
    for change in ({"reading": {**READY, "touched": True}}, {"gate_ok": False}, {"left": ["ia"]}):
        assert ask(**change)[0] != "ok"
    assert {n: (ea.DIR / n).read_bytes() for n in before} == before and ea.attempts() == []


def test_the_press_is_armed_once_only_for_the_page_load_and_the_values_that_were_written_down():
    ea.grant(KEY, CASE, NOW)
    attempt = ea.begin_attempt(KEY, load="load-1", system="greenhouse", url=KEY, now=NOW, sent=SENT)
    assert ea.arm(attempt["id"], "load-2", SENT) == "La página cambió: Hunter no envía."
    assert ea.arm(attempt["id"], "load-1", SENT[:1]) == ea.VERDICTS["cambio"]  # a form that no longer shows what was approved
    assert ea.arm(attempt["id"], "load-1", SENT) == ""
    assert ea.arm(attempt["id"], "load-1", SENT) == "Este envío ya se intentó: Hunter no lo repite."


def test_one_click_before_the_press_cancels_the_attempt_and_it_never_happened():
    ea.grant(KEY, CASE, NOW)
    attempt = ea.begin_attempt(KEY, load="load-1", system="greenhouse", url=KEY, now=NOW, sent=SENT)
    assert ea.revoke(KEY) is True  # the permit was spent at the start, but the person's word holds until the click
    assert ea.arm(attempt["id"], "load-1", SENT) == "El envío se canceló antes del clic."
    assert ea.attempt_of(KEY) is None and ea.sent_today(NOW) == 0
    ea.grant(KEY, CASE, NOW + 1)  # nothing was pressed, so a new permission may be given


def test_an_armed_attempt_cannot_be_cancelled_by_removing_the_permit():
    ea.grant(KEY, CASE, NOW)
    attempt = ea.begin_attempt(KEY, load="load-1", system="greenhouse", url=KEY, now=NOW, sent=SENT)
    ea.arm(attempt["id"], "load-1", SENT)
    assert ea.revoke(KEY) is False and ea.attempt_of(KEY)["id"] == attempt["id"]


def test_a_receipt_of_hunters_own_send_in_the_roles_folder_counts_as_an_earlier_attempt(tmp_path):
    assert ea.has_receipt(tmp_path) is False
    ea.grant(KEY, CASE, NOW)
    attempt = ea.begin_attempt(KEY, load="load-1", system="greenhouse", url=KEY, now=NOW, sent=SENT)
    ea.write_receipt(tmp_path, attempt)
    assert ea.has_receipt(tmp_path) is True  # it travels with the role's folder to another Mac
    receipt = json.loads((tmp_path / ".envio.json").read_text())[0]
    assert receipt["sent"] == SENT and receipt["outcome"] == "desconocida"
    (tmp_path / ".envio.json").write_text("{", encoding="utf-8")
    assert ea.has_receipt(tmp_path) is True  # a receipt that cannot be read is never a reason to send


def test_without_a_permit_nothing_is_sent_even_when_everything_else_holds():
    earn()
    assert ask()[0] == "sin_permiso"


def test_a_system_that_has_not_earned_sending_is_not_sent_to_and_the_line_counts_the_applications():
    earn(mine=4, total=20)
    ea.grant(KEY, CASE, NOW)
    assert ask() == ("sin_ganar", "Este sistema aún no gana el envío: 4 de 10 tuyas sin corregir un campo.")


def test_an_earlier_attempt_blocks_a_new_one_even_with_a_fresh_permit_written_by_hand():
    earn()
    ea.grant(KEY, CASE, NOW)
    ea.begin_attempt(KEY, load="l", system="greenhouse", url=KEY, now=NOW)
    ea._write("permisos.json", {KEY: {"granted": NOW, "expires": NOW + DAY, "case": CASE}})
    assert ask()[0] == "intento_previo"


def test_the_daily_cap_starts_at_3_and_the_fourth_role_of_a_day_is_left_for_the_person():
    earn()
    for n in range(3):
        role = f"https://job-boards.greenhouse.io/exampleco/jobs/{n}"
        ea.grant(role, CASE, NOW)
        ea.begin_attempt(role, load="l", system="greenhouse", url=role, now=NOW + n)
    ea.grant(KEY, CASE, NOW)
    assert ea.cap() == 3 and ask() == ("tope", "Ya llegaste al tope de 3 envíos de hoy.")
    with pytest.raises(ValueError, match="tope"):
        ea.begin_attempt(KEY, load="l", system="greenhouse", url=KEY, now=NOW)
    ea.set_cap(4)
    assert ask()[0] == "ok"


def test_the_cap_is_a_number_from_1_to_10():
    for bad in (0, 11, "3", None, True):
        with pytest.raises(ValueError):
            ea.set_cap(bad)
    ea.set_cap(10)
    assert ea.cap() == 10


BREAKERS = [dict(row={"status": "Applied"}), dict(gate_ok=False), dict(own_page=False), dict(left=["ia"]),
            dict(reading={**READY, "state": "missing"}), dict(reading={**READY, "touched": True}),
            dict(case={**CASE, "answers": "0" * 64}), dict(system="pagina")]


def test_hunter_may_send_exactly_when_no_condition_is_broken_in_any_combination():
    earn()
    ea.grant(KEY, CASE, NOW)
    for mask in range(1 << len(BREAKERS)):
        changes = {}
        for n, breaker in enumerate(BREAKERS):
            if mask >> n & 1:
                changes.update(breaker)
        assert (ask(**changes)[0] == "ok") == (mask == 0), changes


def test_a_later_measurement_never_replaces_the_confirmed_send_of_a_role():
    sent_by_person(KEY, "greenhouse", 0, NOW)
    ea.record_application(KEY, "greenhouse", "persona", 5, NOW + 100, load="other")
    assert ea.applied(KEY) and [x["changed"] for x in ea.registro() if x["key"] == KEY] == [0]


def test_the_shipped_build_leaves_the_click_to_the_person_until_withdrawal_is_proven():
    """Intent: «dejarme el clic hasta garantizar la retirada». Pinned without overriding it; mechanics tests switch it on themselves."""
    assert ea.WITHDRAWAL_PROVEN is False


def test_19_applications_by_the_person_and_one_of_hunters_do_not_unlock_a_system():
    """Intent: a system earns sending only from the person's own applications; Hunter's own send neither adds nor erases."""
    earn(mine=10, total=19)
    ea.record_application(KEY + "auto", "greenhouse", "hunter", 0, NOW - 100)
    ea.confirm_application(KEY + "auto", "thanks", NOW - 99)
    assert ea.unlock_progress("greenhouse") == (10, 19) and not ea.unlocked("greenhouse")
