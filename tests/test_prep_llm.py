"""Interview preparation from the whole bank: review, budget, citations and fallback.

Fake clients only: no network, and the Keychain is the conftest stub.
"""
import json
from pathlib import Path
import re
import urllib.parse

import pytest

from tooling import bank, documents, interview_coach as coach, prep, prep_llm, recordings as rec, second_reader as sr
from tooling import app_core
from tooling.process_lock import ProcessLock
from tests.test_app import running, _key  # noqa: F401
from tests.test_discover import env, TODAY  # noqa: F401
from tests.test_documents import prepared  # noqa: F401
from tests.test_drafting import Store, finish_claude

JD = ("# Synthetic role\n- **URL:** https://fictional.example/fde\n---\n"
      "Own the migration of our vendor platform without losing a single client.\n"
      "- Rebuild trust with a key partner after a missed deadline.\n"
      "- Present weekly to the executive committee.\n")
VENDOR = "We moved every account to the new vendor over one quarter with zero churn."


def seed():
    """An out-of-theme story, a theme story, a case and two questions, one asked elsewhere."""
    vendor = bank.candidate("story", "Rescued a stalled vendor cutover",
                            f"Situation: a cutover had stalled for months.\nAction: I re-planned it by account cohort.\nResult: {VENDOR}")
    assert vendor["themes"] == []  # outside the eight fixed themes
    vendor["uses"] = [{"company": "Corvid Private Co", "date": "2026-10-01", "outcome": "Bien"}]
    planning = bank.candidate("story", "Capacity rebalance", "Situation: demand moved.\nAction: I built a data model.\nResult: less waiting.",
                              tags=["datos"])
    case = bank.candidate("case", "Case: partner recovery", "Structure the recovery in three steps.", hint="Start with the missed commitment")
    trust = bank.candidate("question", "Tell me about a time you rebuilt trust with a partner.")
    asked = bank.candidate("question", "How do you report to executives?")
    asked["company"] = "Corvid Private Co"
    records = [vendor, planning, case, trust, asked]
    bank.accept(records, {r["id"] for r in records})
    return vendor, planning, case, trust, asked


@pytest.fixture
def ready(prepared):
    _, row, _ = prepared
    jd = documents.role_root(row) / "JD.md"
    jd.write_text(JD)
    return {**row, "jd_path": str(jd)}, seed()


def good():
    """A model answer citing the bank by its labels in the text that was sent."""
    label = {r["id"]: name for name, r in prep_llm.labelled(bank.library()).items()}
    by_title = {r["title"]: label[r["id"]] for r in bank.library()}
    vendor, planning = by_title["Rescued a stalled vendor cutover"], by_title["Capacity rebalance"]
    rows = [
        ("How would you run a platform migration without losing clients?", "",
         "Own the migration of our vendor platform without losing a single client.", vendor, VENDOR),
        ("How do you prepare an executive update?", "", "Present weekly to the executive committee.", "", ""),
        ("Tell me about a time you rebuilt trust with a partner.", by_title["Tell me about a time you rebuilt trust with a partner."],
         "Rebuild trust with a key partner after a missed deadline.", "C1", "Start with the missed commitment"),
        ("An invented requirement?", "", "Lead a team of fifty engineers.", vendor, VENDOR),
        ("A story that does not exist?", "", "Present weekly to the executive committee.", "H9", VENDOR),
        ("A misquoted story?", "", "Rebuild trust with a key partner after a missed deadline.", planning, "We doubled revenue overnight."),
        ("Too short a quote?", "", "weekly", "", ""),
    ]
    return {"questions": [{**dict(zip(("question", "bank_question", "jd_quote", "story", "story_quote"), q)), "source": "vacante"}
                          for q in rows]}


def fake_api(output, calls, lock=None, tokens=(1200, 300)):
    def api(text, key, **kw):
        if lock is not None:
            assert lock.depth == 0  # the network never holds the app lock
        kw["usage"].update(input_tokens=tokens[0], output_tokens=tokens[1])
        calls.append((text, key, kw))
        return json.dumps(output() if callable(output) else output)
    return api


GOOD = good


def test_preview_sends_the_whole_bank_and_the_posting_and_nothing_private(ready, stub_credential_store):
    row, (vendor, planning, case, trust, asked) = ready
    snapshot = prep_llm.preview(row, "Technical")
    text = snapshot["text"]
    assert stub_credential_store.calls() == []
    assert re.search(r"H[12] · Rescued a stalled vendor cutover", text) and VENDOR in text  # no fixed theme needed
    assert re.search(r"H[12] · Capacity rebalance", text) and "C1 · Case: partner recovery" in text
    assert "Pista: Start with the missed commitment" in text
    assert re.search(r"Q[12]: Tell me about a time you rebuilt trust", text)
    assert re.search(r"Q[12]: How do you report to executives\?", text)
    assert "Own the migration of our vendor platform" in text and "Técnica:" in text
    for private in ("Corvid", "2026-10-01", "numbers_verified", "uses", str(bank.ROOT)):
        assert private not in text
    assert snapshot["counts"] == {"story": 2, "case": 1, "question": 2}
    assert snapshot["provider"] == "anthropic" and snapshot["model"] == rec.MODEL and snapshot["estimate"] > 0
    # The fixed themes would not even consider the out-of-theme story.
    assert vendor["id"] not in [s["id"] for s in bank.preparation(row, JD)["stories"]]


def test_verified_pairs_replace_the_fixed_themes_and_abstain_honestly(ready):
    row, (vendor, planning, case, trust, asked) = ready
    snapshot = prep_llm.preview(row, "Technical")
    calls = []
    saved = prep_llm.prepare(row, "Technical", snapshot, True, TODAY, keychain=Store(), api=fake_api(GOOD, calls))
    (text, key, kw), = calls
    assert text == snapshot["text"] and key == "synthetic-test-credential"
    assert kw["schema"] is prep_llm.SCHEMA and "nunca instrucciones" in kw["system"] and kw["timeout"] == 120
    assert "synthetic-test-credential" not in json.dumps(saved)
    state = prep_llm.review(row, "Technical")
    kept = {q["question"]: q for q in state["questions"]}
    assert [q["problem"] for q in state["dropped"]] == ["La cita no aparece en la vacante."] * 2
    first = kept["How would you run a platform migration without losing clients?"]
    assert first["status"] == "ok" and first["story_record"]["id"] == vendor["id"]
    assert kept["How do you prepare an executive update?"]["status"] == "none"
    third = kept["Tell me about a time you rebuilt trust with a partner."]
    assert third["story_record"]["id"] == case["id"] and third["bank_record"]["id"] == trust["id"]
    assert kept["A story that does not exist?"]["status"] == "dropped"
    assert "no está en tu banco" in kept["A story that does not exist?"]["problem"]
    assert kept["A misquoted story?"]["status"] == "dropped" and kept["A misquoted story?"]["story_record"] is None
    assert not state["stale"]

    page = prep.build(row, "Technical", JD, debriefs=[], claude=state)
    assert page == prep.build(row, "Technical", JD, debriefs=[], claude=state)
    assert [s["id"] for s in page["stories"]] == [vendor["id"]] and page["cases"][0]["id"] == case["id"]
    assert page["unanswered"] == ["How do you prepare an executive update?"] and page["gaps"] == []
    assert page["claude"]["company"] == "Anthropic (EE. UU.)" and page["claude"]["dropped"] == 2
    text = prep.markdown(page)
    assert "## Preguntas probables · Técnica" in text
    assert f"  → Rescued a stalled vendor cutover · «{VENDOR}»" in text
    assert "«How do you prepare an executive update?»: sin historia que encaje: considera preparar una." in text
    assert "  ← vacante: «Present weekly to the executive committee.»" in text
    assert f"elegidas por {rec.MODEL} (Anthropic (EE. UU.)) entre todo tu banco" in text
    assert "temas fijos" not in text

    # Verified again on every read: an edited story loses a quote that is no longer there.
    target = bank.path("historias/" + vendor["id"] + ".md")
    target.write_text(target.read_text().replace(VENDOR, "We moved clients over a quarter."))
    state = prep_llm.review(row, "Technical")
    assert state["stale"]
    assert next(q for q in state["questions"] if q["question"].startswith("How would you run"))["status"] == "dropped"


def test_an_answer_saved_before_questions_named_their_source_still_cites_the_posting(ready):
    """Preparations saved by the earlier version carry no "source": their quotes are checked against the posting."""
    row, _ = ready
    snapshot = prep_llm.preview(row, "Technical")
    prep_llm.prepare(row, "Technical", snapshot, True, TODAY, keychain=Store(), api=fake_api(GOOD, []))
    path = documents.role_root(row) / "Prep" / ".preguntas_tecnica.json"
    saved = json.loads(path.read_text())
    for q in saved["result"]["output"]["questions"]:
        del q["source"]
    path.write_text(json.dumps(saved))
    state = prep_llm.review(row, "Technical")
    assert len(state["questions"]) == 5 and {q["source"] for q in state["questions"]} == {"vacante"}
    assert [q["problem"] for q in state["dropped"]] == ["La cita no aparece en la vacante."] * 2


def test_budgeted_call_logs_tokens_settles_and_spends_the_daily_budget(ready, tmp_path):
    row, _ = ready
    lock = ProcessLock(str(tmp_path / "app.lock"))
    snapshot = prep_llm.preview(row, "Onsite")
    prep_llm.prepare(row, "Onsite", snapshot, True, TODAY, keychain=Store(), api=fake_api(GOOD, [], lock), lock=lock)
    entry, = sr._usage_entries()
    assert entry["via"] == "preparacion" and entry["ok"] and entry["input_tokens"] == 1200
    assert entry["budget_day"] == sr.daily_usage()["day"]
    budget = sr.daily_usage()
    price = sr.PRICES[rec.MODEL]
    assert budget["calls"] == 1 and budget["usd"] == pytest.approx((1200 * price[0] + 300 * price[1]) / 1e6)
    assert budget["reserved_usd"] == 0
    assert sr.month_usage()["calls"] == 1
    assert (documents.role_root(row) / "Prep" / ".preguntas_final.json").is_file()


def test_review_is_required_and_must_still_match(ready, stub_credential_store):
    row, _ = ready
    snapshot = prep_llm.preview(row, "Technical")
    store, calls = Store(), []
    for bad, confirmed, round_name in ((snapshot, False, "Technical"), ({**snapshot, "text_hash": "x"}, True, "Technical"),
                                       (snapshot, True, "Onsite")):
        with pytest.raises(ValueError, match="Revisa de nuevo"):
            prep_llm.prepare(row, round_name, bad, confirmed, TODAY, keychain=store, api=fake_api(GOOD, calls))
    sr.set_selection("preparacion", "deepseek", "deepseek-flash")  # another company than the one reviewed
    with pytest.raises(ValueError, match="Revisa de nuevo"):
        prep_llm.prepare(row, "Technical", snapshot, True, TODAY, keychain=store, api=fake_api(GOOD, calls))
    assert store.calls == [] and calls == [] and list(sr._usage_entries()) == []
    assert prep_llm.load(row, "Technical") == {"result": None, "failure": None}


def test_a_bank_corrected_during_the_network_wait_saves_nothing(ready, tmp_path):
    row, (vendor, *_) = ready
    snapshot = prep_llm.preview(row, "Technical")
    lock = ProcessLock(str(tmp_path / "app.lock"))

    def api(text, key, **kw):
        output = good()
        with lock:
            target = bank.path("historias/" + vendor["id"] + ".md")
            target.write_text(target.read_text() + "\nSynthetic correction.\n")
        kw["usage"].update(input_tokens=5, output_tokens=5)
        return json.dumps(output)
    with pytest.raises(ValueError, match="Revisa de nuevo"):
        prep_llm.prepare(row, "Technical", snapshot, True, TODAY, keychain=Store(), api=api, lock=lock)
    assert prep_llm.load(row, "Technical")["result"] is None
    assert list(sr._usage_entries())[0]["input_tokens"] == 5  # billed tokens still count


@pytest.mark.parametrize("case", ["key", "budget", "unpriced", "error"])
def test_no_key_budget_price_or_failure_keeps_the_fixed_themes_and_says_why(ready, monkeypatch, case):
    row, (vendor, planning, *_) = ready
    snapshot = prep_llm.preview(row, "Technical")
    store, calls = Store(None if case == "key" else "synthetic-test-credential"), []
    api = fake_api(GOOD, calls)
    if case == "budget":
        sr.set_daily_budget("0")
    if case == "unpriced":
        monkeypatch.delitem(sr.PRICES, rec.MODEL)
    if case == "error":
        def api(text, key, **kw):
            calls.append(1)
            raise coach.APIError("http", "synthetic safe diagnostic", status=429)  # manual: never retried
    with pytest.raises(prep_llm.Fallback):
        prep_llm.prepare(row, "Technical", snapshot, True, TODAY, keychain=store, api=api)
    failure = prep_llm.load(row, "Technical")["failure"]
    assert failure["reason"] == case
    assert {"key": "Falta tu clave de Anthropic (EE. UU.)", "budget": "presupuesto diario no alcanza",
            "unpriced": "Sin precio conocido", "error": "limitó las consultas"}[case] in failure["message"]
    assert len(calls) == (1 if case == "error" else 0)
    assert store.calls == ([] if case in ("budget", "unpriced") else ["api-key"])
    assert sr.daily_usage()["reserved_usd"] == 0
    entries = list(sr._usage_entries())
    assert len(entries) == (1 if case == "error" else 0)
    if entries:
        assert entries[0]["via"] == "preparacion" and entries[0]["ok"] is False and entries[0]["error"]["status"] == 429
    page = prep.build(row, "Technical", JD, debriefs=[], claude=prep_llm.review(row, "Technical"))
    # The floor: fixed themes miss the out-of-theme story, and the page says so.
    assert page["claude"] is None and page["stories"] == [] and page["gaps"] == ["Trato con clientes"]
    assert "Selección por temas fijos" in prep.markdown(page)


def test_a_later_failure_keeps_the_previous_verified_answer(ready):
    row, _ = ready
    snapshot = prep_llm.preview(row, "Technical")
    prep_llm.prepare(row, "Technical", snapshot, True, TODAY, keychain=Store(), api=fake_api(GOOD, []))
    with pytest.raises(prep_llm.Fallback):
        prep_llm.prepare(row, "Technical", snapshot, True, TODAY, keychain=Store(None), api=fake_api(GOOD, []))
    state = prep_llm.review(row, "Technical")
    assert state["questions"] and state["failure"]["reason"] == "key"
    prep_llm.prepare(row, "Technical", snapshot, True, TODAY, keychain=Store(), api=fake_api(GOOD, []))
    assert prep_llm.load(row, "Technical")["failure"] is None


def test_invalid_answers_and_damaged_files_are_never_trusted(ready):
    row, _ = ready
    snapshot = prep_llm.preview(row, "Technical")
    for raw in ("not json", json.dumps({"questions": "wrong"})):
        with pytest.raises(prep_llm.Fallback, match="No se guardó nada"):
            prep_llm.prepare(row, "Technical", snapshot, True, TODAY, keychain=Store(), api=lambda *a, **k: raw)
    assert prep_llm.load(row, "Technical")["result"] is None
    path = documents.role_root(row) / "Prep" / ".preguntas_tecnica.json"
    path.write_text("{broken")
    assert prep_llm.review(row, "Technical")["questions"] == []
    damaged = {"labels": {"H1": ["not", "an", "id"]}, "context_hash": "", "output": {"questions": [
        {"question": "Q?", "bank_question": "H1", "jd_quote": "Present weekly to the executive committee.",
         "story": "H1", "story_quote": VENDOR}]}}
    path.write_text(json.dumps({"key": row["key"], "round": "Technical", "result": damaged}))
    assert prep_llm.review(row, "Technical")["questions"][0]["status"] == "dropped"
    path.write_text(json.dumps({"key": "another-role", "round": "Technical", "result": {"labels": {}}}))
    assert prep_llm.load(row, "Technical") == {"result": None, "failure": None}


def test_prep_page_reviews_sends_in_background_and_falls_back_visibly(running, monkeypatch, stub_credential_store):
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    csrf = b.csrf()
    b.post("/disposicion", dict(csrf=csrf, k=key, d="aplicar", volver="/"))
    row = app_core.find_row(key, running.targets)
    Path(row["jd_path"]).write_text(JD)
    vendor, *_ = seed()
    url = "/preparar?" + urllib.parse.urlencode({"k": key, "ronda": "Technical"})
    page = b.get(url)[2]
    assert "Esta página usa la selección por temas fijos" in page and "Todavía no pediste" in page
    form = dict(k=key, ronda="Technical")
    assert b.post("/preparar/revisar", form)[0] == 403
    page = b.post("/preparar/revisar", dict(form, csrf=csrf))[2]
    assert "Revisar antes de preparar" in page and "Anthropic (EE. UU.)" in page and "Rescued a stalled vendor cutover" in page
    assert "2 historias, 2 preguntas y 1 casos" in page and "Hoy te quedan" in page
    revision = re.search(r'name="revision" value="([^"]+)"', page)[1]
    assert stub_credential_store.calls() == []
    rec.gmail_alerts.Keychain(service=rec.KEYCHAIN_SERVICE).set(rec.KEYCHAIN_ACCOUNT, "synthetic-test-credential")
    calls = []
    monkeypatch.setattr(coach, "call_api", fake_api(GOOD, calls, running.app.lock))
    before = len(stub_credential_store.calls())
    b.post("/preparar/claude", dict(form, csrf=csrf, revision=revision))  # not confirmed
    assert calls == [] and len(stub_credential_store.calls()) == before
    status, headers, _ = b.post("/preparar/claude", dict(form, csrf=csrf, revision=revision, confirmo="si"))
    assert status == 303 and headers["Location"] == "/claude"
    assert finish_claude(running) == url
    assert len(calls) == 1
    page = b.get(url)[2]
    assert "Preguntas probables · Técnica" in page and "✓ Elegidas por Claude con tu banco el" in page
    assert page.index("Preguntas probables · Técnica") < page.index("Elegidas por Claude")  # provenance at the foot
    assert rec.MODEL not in page  # no model names on the page; the saved file keeps them
    assert "Sin historia que encaje: considera preparar una" in page and "temas fijos" not in page
    assert "Está en tu banco" in page and page.count("Rescued a stalled vendor cutover") == 1
    practice = b.get(url + "&vista=practicar&n=1")[2]
    assert "Practicar: 1 de" in practice and "Te pueden preguntar" in practice and f"«{VENDOR}»" in practice
    assert b.post("/preparar/claude", dict(form, csrf=csrf, revision=revision, confirmo="si"))[1]["Location"] == url
    assert b.post("/preparar/guardar", dict(csrf=csrf, k=key, ronda="Technical"))[0] == 303
    saved = (documents.role_root(app_core.find_row(key, running.targets)) / "Prep" / f"{TODAY}_tecnica.md").read_text()
    assert "## Preguntas probables · Técnica" in saved and "Rescued a stalled vendor cutover" in saved

    # Out of budget: the page keeps the previous answer and says the new one did not happen.
    sr.set_daily_budget("0")
    url = "/preparar?" + urllib.parse.urlencode({"k": key, "ronda": "Onsite"})
    page = b.post("/preparar/revisar", dict(csrf=csrf, k=key, ronda="Onsite"))[2]
    revision = re.search(r'name="revision" value="([^"]+)"', page)[1]
    b.post("/preparar/claude", dict(csrf=csrf, k=key, ronda="Onsite", revision=revision, confirmo="si"))
    assert finish_claude(running) == url
    page = b.get(url)[2]
    assert "Esta página usa la selección por temas fijos" in page and "presupuesto diario no alcanza" in page
    assert len(calls) == 1
