"""Saved-answer identity of Workday menus: each question keeps its own record, other portals keep the old matching."""
import hashlib
import json

import pytest
import yaml

from tooling import prefill
from tests.support_prefill import ANA


def test_a_menu_takes_a_saved_answer_only_to_the_very_same_question():
    # Intent: a Workday menu is matched to a saved answer by its exact question: symbols count, so one language is not another.
    menu = lambda label: [{"id": "f1", "kind": "menu", "type": "listbox", "name": "", "label": label, "options": []}]
    answers = [{"question": "Experience with C#", "answer": "Yes", "scope": "all", "kind": "choice"}]
    assert prefill.plan(menu("Experience with C#"), {**ANA, "answers": answers}, "k", "workday")[0]["action"] == "fill"
    assert prefill.plan(menu("Experience with C++"), {**ANA, "answers": answers}, "k", "workday")[0]["action"] == "leave"
    assert prefill.plan(menu("Experience with C++"), {**ANA, "answers": []}, "k", "workday")[0]["action"] == "leave"
    trap = {"id": "f2", "kind": "radio", "label": "If you're a human, leave this empty", "options": ["A"]}
    assert prefill.descriptors([trap]) == []


def test_two_answers_that_differ_only_by_a_symbol_are_both_kept_and_other_menus_keep_the_old_matching(tmp_path):
    # Intent: answering only the same question: C++ and C# are saved apart, and a menu that is not Workday's still matches «Preferred shift».
    path = tmp_path / "postular.yaml"
    prefill.save_answer("Experience with C#", "Yes", "all", "choice", path, exact=True)
    prefill.save_answer("Experience with C++", "No", "all", "choice", path, exact=True)
    assert sorted(x["question"] for x in prefill.load_data(path)["answers"]) == ["Experience with C#", "Experience with C++"]
    other = [{"id": "f1", "kind": "menu", "type": "combobox", "name": "", "label": "Preferred shift (required)", "options": []}]
    answers = [{"question": "Preferred shift", "answer": "Remote", "scope": "all", "kind": "choice"}]
    assert prefill.plan(other, {**ANA, "answers": answers}, "k", "lever")[0]["value"] == "Remote"


def test_two_spellings_the_menus_read_as_one_question_keep_their_own_records_and_leave_a_contradiction_to_the_person(tmp_path):
    # Intent: «comparar en Workday; guardar y borrar por separado»: Straße and Strasse are one question for a Workday menu, yet each saved answer
    # keeps its own Borrar; two that disagree are not chosen between, the panel says so, and the question is not offered again as new.
    store, pend = tmp_path / "postular.yaml", tmp_path / "preguntas.json"
    menu = {"id": "f1", "kind": "menu", "type": "listbox", "name": "", "label": "Strasse?", "options": []}
    prefill.save_answer("Straße?", "Yes", "all", "choice", store, exact=True)
    prefill.save_answer("Strasse?", "No", "all", "choice", store, exact=True)
    answers = prefill.load_data(store)["answers"]
    assert [x["answer"] for x in answers] == ["Yes", "No"] and len({prefill.answer_id(x) for x in answers}) == 2
    decision = prefill.plan([menu], {**ANA, "answers": answers}, "k", "workday")
    assert decision[0]["reason"] == "conflicto" and "no coinciden" in decision[0]["note"]
    prefill.remember([menu], decision, {"key": "k", "company": "Example"}, "2026-01-01", pend)
    assert prefill.pending(pend) == []
    prefill.delete_answer(prefill.answer_id(answers[0]), store)
    kept = prefill.load_data(store)["answers"]
    assert [x["question"] for x in kept] == ["Strasse?"]
    assert prefill.plan([menu], {**ANA, "answers": kept}, "k", "workday")[0]["value"] == "No"
    agree = [{**answers[0], "answer": "no"}, answers[1]]
    assert prefill.plan([menu], {**ANA, "answers": agree}, "k", "workday")[0]["value"] == "No"


def test_files_of_the_earlier_version_are_kept_whole_when_the_same_questions_come_back(tmp_path):
    # Intent: updating loses nothing. The earlier version listed «Experience with C++» under the id of its cleaned words, «experience with c»
    # (typed here from that rule); seeing it again lists it once under that id, and «C» and «C#», which that id also fits, get entries of their own.
    pend, store = tmp_path / "preguntas.json", tmp_path / "postular.yaml"
    legacy = hashlib.sha256(b"experience with c|choice").hexdigest()[:12]
    pend.write_text(json.dumps([{"id": legacy, "question": "Experience with C++", "kind": "choice", "options": [], "key": "old", "company": "Example", "seen_on": "2025-12-01"}]), encoding="utf-8")
    store.write_text(yaml.safe_dump({"answers": [{"question": q, "answer": a, "scope": "all", "kind": "choice"} for q, a in (("Straße?", "Yes"), ("Strasse?", "No"))]}), encoding="utf-8")
    seen = lambda label: prefill.remember([field(label)], prefill.plan([field(label)], {**ANA, "answers": []}, "k", "workday"), {"key": "k", "company": "Example"}, "2026-01-02", pend)
    field = lambda label: {"id": "f1", "kind": "menu", "type": "listbox", "name": "", "label": label, "options": []}
    seen("Experience with C++")
    assert [(x["id"], x["question"]) for x in prefill.pending(pend)] == [(legacy, "Experience with C++")]
    seen("EXPERIENCE WITH C++")
    assert [(x["id"], x["question"]) for x in prefill.pending(pend)] == [(legacy, "EXPERIENCE WITH C++")]
    seen("Experience with C")
    seen("Experience with C#")
    listed = {x["question"]: x["id"] for x in prefill.pending(pend)}
    assert sorted(listed) == ["EXPERIENCE WITH C++", "Experience with C", "Experience with C#"] and len(set(listed.values())) == 3 and listed["EXPERIENCE WITH C++"] == legacy
    prefill.drop_pending(listed["Experience with C"], pend)
    assert sorted(x["question"] for x in prefill.pending(pend)) == ["EXPERIENCE WITH C++", "Experience with C#"]
    assert [x["answer"] for x in prefill.load_data(store)["answers"]] == ["Yes", "No"]
    prefill.delete_answer(prefill.answer_id({"question": "Strasse?", "scope": "all"}), store)
    assert [x["question"] for x in prefill.load_data(store)["answers"]] == ["Straße?"]


def test_a_row_a_workday_menu_holds_is_never_taken_by_an_ordinary_selector_and_a_long_question_is_kept_whole(tmp_path):
    # Intent: a Workday menu's pending entry and an ordinary selector's stay two actions; two Workday questions of 301+ characters keep both answers.
    pend, store = tmp_path / "preguntas.json", tmp_path / "postular.yaml"
    legacy = hashlib.sha256(b"experience with c|choice").hexdigest()[:12]
    pend.write_text(json.dumps([{"id": legacy, "question": "Experience with C++", "kind": "choice", "options": [], "key": "old", "company": "Example", "seen_on": "2025-12-01"}]), encoding="utf-8")
    field = lambda label, kind, typ: {"id": "f1", "kind": kind, "type": typ, "name": "", "label": label, "options": ["Yes", "No"] if kind == "select" else []}
    seen = lambda f: prefill.remember([f], prefill.plan([f], {**ANA, "answers": []}, "k", "workday"), {"key": "k", "company": "Example"}, "2026-01-02", pend)
    [seen(field(*args)) for args in (("Experience with C++", "menu", "listbox"), ("Experience with C", "select", "select"))]
    listed = {x["question"]: x for x in prefill.pending(pend)}
    assert listed["Experience with C++"]["id"] == legacy and listed["Experience with C"]["id"] != legacy and "exact" not in listed["Experience with C"]
    long = ["Describe your experience with %s " % ("very " * 70) + end for end in ("Python", "Rust")]
    for label, answer in zip(long, ("Yes", "No")):
        prefill.save_answer(label, answer, "all", "choice", store, exact=True)
    plan = prefill.plan([field(label, "menu", "listbox") for label in long], {**ANA, **prefill.load_data(store)}, "k", "workday")
    assert len(long[0]) > 300 and [d["value"] for d in plan] == ["Yes", "No"]


def test_other_portals_still_update_one_answer_for_a_question_with_and_without_its_required_mark(tmp_path):
    # Intent: «los demás portales siguen como hoy»: «Preferred shift» and «Preferred shift (required)» are one answer that is replaced, not two rows.
    store = tmp_path / "postular.yaml"
    prefill.save_answer("Preferred shift", "Day", "all", "choice", store)
    prefill.save_answer("Preferred shift Required", "Night", "all", "choice", store)
    assert [x["answer"] for x in prefill.load_data(store)["answers"]] == ["Night"]
    prefill.save_answer("Área preferida", "Norte", "all", "choice", store)
    prefill.save_answer("Area preferida", "Sur", "all", "choice", store)
    assert [x["answer"] for x in prefill.load_data(store)["answers"] if "referida" in x["question"]] == ["Sur"]
    pend = tmp_path / "preguntas.json"
    for label in ("Preferred shift", "Preferred shift Required"):
        shift = {"id": "f1", "kind": "select", "name": "", "label": label, "options": ["Day", "Night"]}
        prefill.remember([shift], prefill.plan([shift], {**ANA, "answers": []}, "k", "lever"), {"key": "k", "company": "Example"}, "2026-01-01", pend)
    assert [x["question"] for x in prefill.pending(pend)] == ["Preferred shift Required"] and "exact" not in prefill.pending(pend)[0]


def test_the_id_of_an_ordinary_question_is_the_one_an_earlier_version_gave_it():
    # Intent: updating loses nothing: a question whose own form adds nothing to its cleaned words keeps the id it had, so earlier answers and
    # pending entries still match. The expected id is typed from the earlier formula (sha256 of «cleaned|scope»).
    answer = {"question": "Is your name?", "scope": "all"}
    assert prefill.answer_id(answer) == hashlib.sha256(b"is your name|all").hexdigest()[:12]


@pytest.mark.parametrize("first, second", [("Experience with C#", "Experience with C++"), ("Version 1.2?", "Version 1-2?"), ("Can you work required overtime?", "Can you work optional overtime?"), ("Is travel required?", "Is travel optional?"), ("Teams of < 10 people?", "Teams of > 10 people?")])
def test_pending_questions_that_differ_only_by_a_symbol_stay_two_and_each_is_filled_from_its_own_answer(tmp_path, first, second):
    # Intent: the normal route (questions left to the person, answered in Mis datos) keeps two questions Workday tells apart (C++ and C#,
    # 1.2 and 1-2) apart from first sight to the fill, on the plan's own decisions.
    pend, store = tmp_path / "preguntas.json", tmp_path / "postular.yaml"
    menu = lambda n, label: {"id": n, "kind": "menu", "type": "listbox", "name": "", "label": label, "options": []}
    fields = [menu("f1", first), menu("f2", second)]
    decisions = prefill.plan(fields, {**ANA, "answers": []}, "k", "workday")
    prefill.remember(fields, decisions, {"key": "k", "company": "Example"}, "2026-01-01", pend)
    assert sorted(x["question"] for x in prefill.pending(pend)) == sorted([first, second])
    for q, answer in zip(sorted(prefill.pending(pend), key=lambda x: x["question"] != first), ("Yes", "No")):  # as the form saves a pending question: its own flag goes with it
        prefill.save_answer(q["question"], answer, "all", q["kind"], store, exact=q.get("exact"))
    answers = prefill.load_data(store)["answers"]
    assert [d["value"] for d in prefill.plan(fields, {**ANA, "answers": answers}, "k", "workday")] == ["Yes", "No"]