import io
import json
from pathlib import Path
import re
import urllib.parse

import pytest

from tooling import applications as a, bank, claims, documents, drafting, interview_coach as coach, prep, recordings as rec
from tooling import app_core, workflow
from tests.test_discover import env, TODAY  # noqa: F401
from tests.test_documents import prepared  # noqa: F401
from tests.test_app import running, _db, _key  # noqa: F401
from tests.test_decision_cards import button, press, read

MASTER = """# Ana Ficticia
## Northwind Logistics · Operations Lead · 2021-2024
- Built a capacity model in SQL that cut waiting times by 12%.
- Led a team of 6 analysts across 3 regions.
- Deployed an LLM support agent that resolved 40% of tickets.
"""
VARIANT = """# Ana Ficticia · AI Builder
## Experiencia
- Led a team of 6 analysts across 3 regions.
- Built a capacity model in SQL that cut waiting times by 12%.
- Built synthetic evaluation tools.
"""
JD = ("# Synthetic\n---\nPartner with enterprise clients to deploy LLM agents.\n"
      "Design evaluation harnesses for support agents.\nRemote, Latin America.\n")
OUTPUT = {  # each "source" is the line the model names; the invented change and sentence name one that lacks them
    "cv_changes": [
        {"before": "Built synthetic evaluation tools.", "source": "M5",
         "after": "Deployed an LLM support agent that resolved 40% of tickets.",
         "move_up": True, "jd_quote": "Partner with enterprise clients to deploy LLM agents.", "why": "Matches deployment."},
        {"before": "Led a team of 6 analysts across 3 regions.", "source": "M4",
         "after": "Led a team of 9 analysts at Google across 3 regions.",
         "move_up": False, "jd_quote": "Design evaluation harnesses for support agents.", "why": "Invented on purpose."},
        {"before": "A line that is not in the variant.", "source": "M3",
         "after": "Built a capacity model in SQL that cut waiting times by 12%.",
         "move_up": False, "jd_quote": "Remote, Latin America.", "why": "Wrong anchor."},
    ],
    "cover_note": [
        {"source": "", "text": "Hola equipo de Fictional: la vacante pide desplegar agentes LLM con clientes."},
        {"source": "M5", "text": "Deployed an LLM support agent that resolved 40% of tickets."},
        {"source": "M4", "text": "Llevo 10 años liderando equipos."},
        {"source": "", "text": "Me encantaría conversar."}],
    "likely_questions": [
        {"question": "How would you evaluate a support agent?", "jd_quote": "Design evaluation harnesses for support agents.", "story": "H1"},
        {"question": "An invented question?", "jd_quote": "Not in the description at all.", "story": "H9"},
    ],
}


def setup_material(row, variant_dir=None):
    master = documents.CV_ROOT / "maestro.md"
    master.parent.mkdir(parents=True, exist_ok=True)
    master.write_text(MASTER)
    (Path(variant_dir or a.VARIANTS_DIR)).mkdir(parents=True, exist_ok=True)
    story = bank.candidate("story", "Support agent rollout",
                           "Situation: tickets grew.\nAction: I deployed an LLM support agent.\nResult: it resolved 40% of tickets.",
                           tags=["automatizacion"])
    bank.accept([story], {story["id"]})
    return story


@pytest.fixture
def drafted(prepared):
    env, row, result = prepared
    setup_material(row)
    (Path(a.VARIANTS_DIR) / "AI-Builder.md").write_text(VARIANT)
    jd = documents.role_root(row) / "JD.md"
    jd.write_text(JD)
    row = {**row, "jd_path": str(jd)}
    return env, row, result


class Store:
    def __init__(self, key="synthetic-test-credential"):
        self.key, self.calls = key, []

    def get(self, account):
        self.calls.append(account)
        return self.key


def fake_api(output, calls):
    def api(text, key, **kw):
        kw['usage'].update(input_tokens=19, output_tokens=13)
        calls.append((text, key, kw))
        return json.dumps(output)
    return api


def test_tracer_requires_numbers_names_and_verified_story_figures():
    stories = [{"label": "H1", "title": "Pricing", "body": "Action: I ran a pricing committee.\nResult: margin up 3 points.",
                "numbers_verified": False}]
    passages = claims.sources(MASTER, stories)
    ok = claims.check("At Northwind Logistics I built a SQL capacity model that cut waiting by 12%.", passages, strict=True)[0]
    assert ok["status"] == "ok" and ok["source"] == "CV maestro · línea 3"
    single = claims.check("Deployed an LLM support agent that resolved 40% of tickets.", passages, strict=True)[0]
    assert single["quote"] == "Deployed an LLM support agent that resolved 40% of tickets."
    assert "15" in claims.check("Cut waiting times by 15% with a SQL capacity model.", passages, strict=True)[0]["reason"]
    assert "google" in claims.check("Led a team of 6 analysts at Google.", passages, strict=True)[0]["reason"]
    assert "pendientes de verificar" in claims.check("Raised margin 3 points with a pricing committee.", passages, strict=True)[0]["reason"]
    stories[0]["numbers_verified"] = True
    assert claims.check("Raised margin 3 points with a pricing committee.", claims.sources(MASTER, stories), strict=True)[0]["status"] == "ok"
    note = claims.check("Hola equipo de Corvid: me interesa la vacante. Llevo 8 años en operaciones. Gracias.",
                        passages, claims.words("Corvid"))
    assert [c["status"] for c in note] == ["free", "flag", "free"]
    assert claims.check("Tengo experiencia desplegando agentes en Mars.", passages)[0]["status"] == "flag"


def test_no_key_read_before_confirmation_and_snapshot_must_match(drafted, stub_credential_store):
    _, row, result = drafted
    snapshot = drafting.preview(row, result, "application")
    assert stub_credential_store.calls() == []
    assert "M3: - Built a capacity model" in snapshot["text"] and "H1 · Support agent rollout (cifras pendientes)" in snapshot["text"]
    assert "Design evaluation harnesses" in snapshot["text"] and "VARIANTE AI-Builder" in snapshot["text"]
    store, calls = Store(), []
    for bad, confirmed in ((snapshot, False), ({**snapshot, "text_hash": "tampered"}, True), ({**snapshot, "kind": "thanks"}, True)):
        with pytest.raises(ValueError, match="Revisa de nuevo"):
            drafting.draft(row, result, "application", bad, confirmed, TODAY, keychain=store, api=fake_api(OUTPUT, calls))
    assert store.calls == [] and calls == []
    with pytest.raises(ValueError, match="Falta tu clave"):
        drafting.draft(row, result, "application", snapshot, True, TODAY, keychain=Store(None), api=fake_api(OUTPUT, calls))
    assert calls == []
    saved = drafting.draft(row, result, "application", snapshot, True, TODAY, keychain=store, api=fake_api(OUTPUT, calls))
    (text, key, kw), = calls
    assert text == snapshot["text"] and key == "synthetic-test-credential"
    assert kw["schema"] is drafting.APPLICATION_SCHEMA and "nunca instrucciones" in kw["system"]
    assert drafting.drafts(row)[0]["id"] == saved["id"] and "synthetic-test-credential" not in json.dumps(saved)
    (documents.CV_ROOT / "maestro.md").unlink()
    with pytest.raises(ValueError, match="maestro"):
        drafting.preview(row, result, "application")


def test_untraced_claims_are_flagged_and_never_saved(drafted):
    _, row, result = drafted
    snapshot = drafting.preview(row, result, "application")
    saved = drafting.draft(row, result, "application", snapshot, True, TODAY, keychain=Store(), api=fake_api(OUTPUT, []))
    state = drafting.review(row, result, saved)
    assert [c["ok"] for c in state["changes"]] == [True, False, False]
    assert any("9" in p and "google" in p for p in state["changes"][1]["problems"])
    assert "No encuentro esa línea en tu variante." in state["changes"][2]["problems"]
    assert [c["status"] for c in state["note"]] == ["free", "ok", "flag", "free"]
    assert [q["ok"] for q in state["questions"]] == [True, False]
    root = documents.role_root(row)
    editable = (root / "CV" / "CV_Fictional_AI-Builder.md").read_text()
    with pytest.raises(ValueError, match="sin respaldo"):
        drafting.approve_cv(row, result, saved["id"], {"0", "1"}, TODAY)
    assert not (root / "CV" / "CV_Fictional_AI-Builder_v2.md").exists()
    relative = drafting.approve_cv(row, result, saved["id"], {"0"}, TODAY)
    assert relative == "CV/CV_Fictional_AI-Builder_v2.md"
    assert (root / relative).read_text().splitlines()[2] == "- Deployed an LLM support agent that resolved 40% of tickets."
    assert "evaluation tools" not in (root / relative).read_text()
    assert "Deployed an LLM support agent" in documents.text(root / "CV" / "CV_Fictional_AI-Builder_v2.docx")
    assert (root / "CV" / "CV_Fictional_AI-Builder.md").read_text() == editable
    changes = (root / "CV" / "cambios.md").read_text()
    assert changes.startswith("# Cambios contra la variante") and "PENDIENTE en Documentos" in changes
    assert "✓ CV maestro · línea 5" in changes and "1 de 1 afirmaciones" in changes and "Google" not in changes
    with pytest.raises(ValueError, match="sin respaldo"):
        drafting.approve_note(row, result, saved["id"], TODAY)
    cover = (root / "CoverLetter_Fictional.md").read_text()
    traced = saved["output"]["cover_note"].replace(" Llevo 10 años liderando equipos.", "")
    drafting.edit(row, result, saved["id"], "note", traced)
    assert drafting.approve_note(row, result, saved["id"], TODAY) == "CoverLetter_Fictional_v2.md"
    assert (root / "CoverLetter_Fictional.md").read_text() == cover
    with pytest.raises(ValueError, match="Ya guardaste"):
        drafting.edit(row, result, saved["id"], "note", "Hola.")
    assert [q["question"] for q in drafting.likely_questions(row)] == ["How would you evaluate a support agent?"]
    assert drafting.likely_questions(row)[0]["story_title"] == "Support agent rollout"
    page = prep.markdown(prep.build(row, "Technical", JD, debriefs=[], likely=drafting.likely_questions(row)))
    assert "## Preguntas probables (borrador verificado)\n- How would you evaluate a support agent?" in page
    twice = [OUTPUT["cv_changes"][0], {**OUTPUT["cv_changes"][0], "after": "Built a capacity model in SQL that cut waiting times by 12%."}]
    with pytest.raises(ValueError, match="misma línea"):
        drafting.apply_changes(VARIANT, twice)


def test_each_note_sentence_reaches_the_gate_alone_even_without_its_stop(drafted):
    # Intent: most real cover notes should pass the one-fact-per-sentence gate, so the model writes the note
    # sentence by sentence and the gate must check each of them alone, never two run together.
    _, row, result = drafted
    snapshot = drafting.preview(row, result, "application")
    reply = {**OUTPUT, "cover_note": [
        {"source": "", "text": "Hola equipo de Fictional:"},
        {"source": "M5", "text": "Deployed an LLM support agent that resolved 40% of tickets"},
        {"source": "M4", "text": "Led a team of 6 analysts across 3 regions."}]}
    saved = drafting.draft(row, result, "application", snapshot, True, TODAY, keychain=Store(), api=fake_api(reply, []))
    assert saved["output"]["cover_note"] == ("Hola equipo de Fictional. Deployed an LLM support agent that resolved "
                                             "40% of tickets. Led a team of 6 analysts across 3 regions.")
    assert [c["status"] for c in drafting.review(row, result, saved)["note"]] == ["free", "ok", "ok"]


def test_a_courtesy_line_the_tracer_flags_leaves_the_note_and_a_flagged_fact_stays_marked(drafted):
    # Intent: most real cover notes should pass the strict gate without loosening it. In the recorded runs the model
    # put the posting's figures in its greeting or closing, which marked notes whose every fact traced.
    _, row, result = drafted
    snapshot = drafting.preview(row, result, "application")
    reply = {**OUTPUT, "cover_note": [
        {"source": "", "text": "I am applying for the role at Fictional."},
        {"source": "M5", "text": "I deployed an LLM support agent that resolved 40% of tickets."},
        {"source": "M4", "text": "I led a team of 9 analysts across 3 regions."},
        {"source": "", "text": "I would welcome the chance to bring that work to Fictional's 300 clients."}]}
    saved = drafting.draft(row, result, "application", snapshot, True, TODAY, keychain=Store(), api=fake_api(reply, []))
    assert saved["output"]["cover_note"] == ("I am applying for the role at Fictional. I deployed an LLM support agent "
                                             "that resolved 40% of tickets. I led a team of 9 analysts across 3 regions.")
    assert [c["status"] for c in drafting.review(row, result, saved)["note"]] == ["free", "ok", "flag"]
    unbacked = {**OUTPUT, "cover_note": [{"source": "", "text": "Fictional's 300 clients need this work."}]}
    with pytest.raises(ValueError, match="No se guardó nada"):
        drafting.draft(row, result, "application", snapshot, True, TODAY, keychain=Store(), api=fake_api(unbacked, []))
    assert [d["id"] for d in drafting.drafts(row)] == [saved["id"]]


def test_invalid_or_refused_answers_save_nothing(drafted):
    _, row, result = drafted
    snapshot = drafting.preview(row, result, "application")
    for answer in ("not json", json.dumps({"cv_changes": "wrong"})):
        with pytest.raises(ValueError, match="No se guardó nada"):
            drafting.draft(row, result, "application", snapshot, True, TODAY, keychain=Store(), api=lambda *a, **k: answer)
    assert drafting.drafts(row) == []
    requests = []

    def opener(request, **kw):
        requests.append(request)
        return io.BytesIO(json.dumps({"stop_reason": "refusal", "content": [{"type": "text", "text": "{}"}]}).encode())
    with pytest.raises(ValueError, match="No pude consultar Claude"):
        coach.call_api("Reviewed text", "synthetic-test-credential", opener, schema=drafting.NUDGE_SCHEMA)
    payload = json.loads(requests[0].data)
    assert payload["output_config"]["format"] == {"type": "json_schema", "schema": drafting.NUDGE_SCHEMA}
    assert requests[0].full_url == "https://api.anthropic.com/v1/messages"


def finish_claude(running):
    job = next(s['llm_job'] for s in running.app.sessions.values() if s.get('llm_job'))
    assert job['done'].wait(3), 'fake Claude worker did not finish'
    status, headers, _ = running.browser.get('/claude')
    assert status == 303
    return headers['Location']


def test_http_drafts_copy_open_and_ask_without_sending(running, monkeypatch, stub_credential_store, tmp_path):
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    row = app_core.find_row(key, running.targets)
    setup_material(row)
    (tmp_path / "cv-variants").mkdir(exist_ok=True)
    (tmp_path / "cv-variants" / "Program-Regulated.md").write_text(VARIANT)
    url = "/borrador?k=" + urllib.parse.quote(key, safe="")
    assert b.get(url, cookie=False)[0] == 403
    csrf = b.csrf()
    b.post("/disposicion", dict(csrf=csrf, k=key, d="aplicar", volver="/"))
    assert "Redactar con Claude" in b.get(url)[2]
    page = b.post("/borrador/revisar", dict(csrf=csrf, k=key, tipo="application"))[2]
    assert "Revisar antes de redactar" in page and "Built a capacity model" in page
    revision = re.search(r'name="revision" value="([^"]+)"', page).group(1)
    assert stub_credential_store.calls() == []
    rec.gmail_alerts.Keychain(service=rec.KEYCHAIN_SERVICE).set(rec.KEYCHAIN_ACCOUNT, "synthetic-test-credential")
    calls = []
    output = {**OUTPUT, "cv_changes": OUTPUT["cv_changes"][:2]}
    monkeypatch.setattr(drafting.coach, "call_api", fake_api(output, calls))
    before = len(stub_credential_store.calls())
    b.post("/borrador/redactar", dict(csrf=csrf, k=key, tipo="application", revision=revision))
    assert calls == [] and len(stub_credential_store.calls()) == before
    assert b.post("/borrador/redactar", dict(csrf=csrf, k=key, tipo="application", revision=revision, confirmo="si"))[0] == 303
    assert finish_claude(running) == url
    assert len(calls) == 1 and calls[0][1] == "synthetic-test-credential"
    page = b.get(url)[2]
    assert "Qué cambió · 2" in page and "No se puede incluir" in page and "⚠" in page
    assert "Copiar la nota" not in page
    draft_id = drafting.drafts(app_core.find_row(key, running.targets))[0]["id"]
    b.post("/borrador/nota", dict(csrf=csrf, k=key, id=draft_id))
    assert "Copiar la nota" not in b.get(url)[2]
    b.post("/borrador/editar", dict(csrf=csrf, k=key, id=draft_id, parte="note",
                                    texto="Hola equipo: me interesa la vacante. Deployed an LLM support agent that resolved 40% of tickets."))
    b.post("/borrador/nota", dict(csrf=csrf, k=key, id=draft_id))
    page = b.get(url)[2]
    assert "Copiar la nota y abrir la página oficial" in page and "¿la enviaste?" in page
    assert _db(running, "SELECT status FROM opportunities WHERE key=?", (key,))[0][0] == "To Apply"
    message = "/mensaje?" + urllib.parse.urlencode({"k": key, "tipo": "referral"})
    page = b.get(message)[2]
    assert "Redactar con Claude" in page
    page = b.post("/borrador/revisar", dict(csrf=csrf, k=key, tipo="referral"))[2]
    revision = re.search(r'name="revision" value="([^"]+)"', page).group(1)
    monkeypatch.setattr(drafting.coach, "call_api", fake_api({"message": "me interesa la vacante y me gustaría saber si puedes referirme."}, calls))
    status, headers, _ = b.post("/borrador/redactar", dict(csrf=csrf, k=key, tipo="referral", revision=revision, confirmo="si"))
    assert status == 303 and headers['Location'] == '/claude'
    destination = finish_claude(running)
    assert 'borrador=' in destination
    page = b.get(destination)[2]
    assert "Borrador de Claude, verificado" in page and "me gustaría saber si puedes referirme" in page
    assert _db(running, "SELECT * FROM outreach") == []


def test_a_message_says_what_a_draft_lacks_and_a_refused_review_stays_on_it(running, tmp_path):
    """The follow-up's «Redactar con Claude» box names what a draft still needs instead of offering a button that
    leads elsewhere; once offered, a review that fails returns to the same message with the reason."""
    b = running.browser
    key = _key(running, "Senior Program Manager, Operations")
    workflow.decide(key, "To Apply", "2026-11-18")
    workflow.transition(key, "Applied", "To Apply", "2026-11-18")
    message = "/mensaje?" + urllib.parse.urlencode({"k": key, "tipo": "followup"}, quote_via=urllib.parse.quote)
    page = b.get(message)[2]
    assert "Sigo interesado" not in page and "El puesto me sigue interesando" in page
    assert f'{drafting.NO_MASTER} <a href="/documentos?seccion=maestro">Ir a Maestro</a>' in page
    assert not [f for f in read(page).forms if f["action"] == "/borrador/revisar"]
    setup_material(app_core.find_row(key, running.targets))
    page = b.get(message)[2]
    assert "Falta tu variante Program-Regulated del CV" in page and "Ir a Maestro" not in page
    assert not [f for f in read(page).forms if f["action"] == "/borrador/revisar"]
    (tmp_path / "cv-variants").mkdir(exist_ok=True)
    (tmp_path / "cv-variants" / "Program-Regulated.md").write_text(VARIANT)
    page = read(b.get(message)[2])
    form, _ = button(page, "Revisar lo que se enviará")
    assert form["fields"]["volver"] == message
    drafting.master_path().unlink()  # gone between drawing the message and pressing its button
    status, headers, _ = press(b, page, "Revisar lo que se enviará")
    assert (status, headers["Location"]) == (303, message)
    assert f'<p class="flash err">{drafting.NO_MASTER}</p>' in b.get(message)[2]
    drafting.master_path().write_text(MASTER)
    status, _, shown = press(b, read(b.get(message)[2]), "Revisar lo que se enviará")
    assert status == 200 and "Revisar antes de redactar" in shown and "seguimiento de la postulación" in shown
    drafting.master_path().unlink()
    status, headers, _ = b.post("/borrador/revisar", dict(csrf=b.csrf(), k=key, tipo="application"))
    assert (status, headers["Location"]) == (303, "/vacante?k=" + urllib.parse.quote(key, safe=""))  # no message to return to
