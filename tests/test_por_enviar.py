"""Por enviar: one confirm prepares each role's case (tailored CV, cover note, answers) and per-person messages
(the plan's «Done» for this screen; the batch runs tooling/caso.py, whose gates tests/test_caso.py owns).

Every number below is typed from the synthetic fixtures, never read back from the code under test.
"""
import json
import re
import threading
import time
import urllib.parse
from pathlib import Path

import pytest

from tooling import (app_core, applications, cv_gen, drafting, linkedin_connections, outreach, providers, recordings as rec,
                     referrals, second_reader as sr)
from tests.test_app import running, _db, _key, _force_recommendation  # noqa: F401 (fixture)
from tests.test_discover import env, TODAY  # noqa: F401 (fixture)
from tests.test_drafting import VARIANT, setup_material

ROLES = ("Senior Program Manager, Operations", "Operations Manager", "Head of Operations")
CSV = ("First Name,Last Name,Company,Position,Email Address,URL\n"
       "Rosa,Quintero,Example Co,Operations Director,rosa@fictional.example,https://www.linkedin.com/in/fictional-a\n"
       "Mario,Vela,Example Co,Talent Acquisition,mario@fictional.example,https://www.linkedin.com/in/fictional-l\n")
NAMES = ("Rosa", "Quintero", "Mario", "Vela")
# Replies every gate passes against tests/test_drafting.MASTER: each line is one of its lines word for word.
CV = {"headings": {"summary": "Summary", "skills": "Skills", "experience": "Experience", "education": "Education",
                   "courses": "Courses"},
      "headline": "Operations Lead", "summary": "Built a capacity model in SQL that cut waiting times by 12%.",
      "skills": [], "education": [], "courses": [],
      "roles": [{"title": "Operations Lead", "company": "Northwind Logistics", "place": "", "dates": "2021-2024",
                 "bullets": [{"label": "", "text": "Led a team of 6 analysts across 3 regions."}]}]}
NOTE = {"cv_changes": [], "likely_questions": [],
        "cover_note": [{"source": "M5", "text": "Deployed an LLM support agent that resolved 40% of tickets."}]}


@pytest.fixture
def batch(running, tmp_path, monkeypatch):
    monkeypatch.setattr(linkedin_connections, "CONNECTIONS_PATH", str(_write(tmp_path / "Connections.csv", CSV)))
    monkeypatch.setattr(referrals, "MANUAL_PATH", str(tmp_path / "none.yaml"))
    _force_recommendation(monkeypatch, "APPLY", 90.0)
    keys = [_key(running, title) for title in ROLES]
    setup_material(app_core.find_row(keys[0], running.targets))
    (tmp_path / "cv-variants").mkdir(exist_ok=True)
    (tmp_path / "cv-variants" / "Program-Regulated.md").write_text(VARIANT)
    rec.gmail_alerts.Keychain(service=rec.KEYCHAIN_SERVICE).set(rec.KEYCHAIN_ACCOUNT, "synthetic-test-credential")
    b = running.browser
    for key in keys:
        assert b.post("/disposicion", dict(csrf=b.csrf(), k=key, d="aplicar", volver="/"))[0] == 303
    assert [r[0] for r in _db(running, "SELECT status FROM opportunities WHERE key IN (?,?,?)", keys)] == ["To Apply"] * 3
    return running, keys


def _write(path, text):
    path.write_text(text, encoding="utf-8")
    return path


class FakeApi:
    """The model: answers each request by the schema it carries, with a reply from `replies` (CV, NOTE by default)."""

    def __init__(self, tokens=(19, 13), fail_for=None, replies=None):
        self.requests, self.tokens, self.fail_for = [], tokens, fail_for
        self.replies = {"cv": CV, "application": NOTE, **(replies or {})}

    def __call__(self, text, key, **kw):
        self.requests.append((text, key))
        kw["usage"].update(input_tokens=self.tokens[0], output_tokens=self.tokens[1])
        if self.fail_for and self.fail_for in text:
            raise drafting.coach.APIError("network", "No pude conectar.")
        schema = kw["schema"]
        step = "cv" if schema is cv_gen.SCHEMA else "answers" if "answers" in schema["properties"] else "application"
        return json.dumps(self.replies[step])


def reads(store):
    return [c for c in store.calls() if c[0] == "find-generic-password"]


def review(b):
    page = b.post("/por-enviar/revisar", dict(csrf=b.csrf()))[2]
    return page, re.search(r'name="revision" value="([^"]+)"', page).group(1)


def wait_batch(env):
    for _ in range(300):
        lotes = [s["lote"] for s in env.app.sessions.values() if s.get("lote")]
        if lotes and not lotes[0]["running"]:
            return lotes[0]
        time.sleep(.05)
    raise AssertionError("the batch did not finish")


def confirm(env, token):
    b = env.browser
    assert b.post("/por-enviar/redactar", dict(csrf=b.csrf(), revision=token, confirmo="si"))[0] == 303
    return wait_batch(env)


def drafts_of(env, keys, kind="application"):
    rows = [app_core.find_row(k, env.targets) for k in keys]
    return [len(cv_gen.drafts(r) if kind == "cv" else drafting.drafts(r, kind)) for r in rows]


def outcomes(lote):
    return {k: {step: s["outcome"] for step, s in r["steps"].items()} for k, r in lote["results"].items()}


def test_a_role_without_its_own_cv_names_the_pdf_the_fill_would_upload(batch):
    # Intent (SCR-1162, textos): «CV para la vacante» names the variant PDF «Llenar en Hunter» uploads, not «Sin CV».
    env, keys = batch
    variants = Path(applications.VARIANTS_DIR)
    variants.mkdir(parents=True, exist_ok=True)
    (variants / "Program-Regulated.pdf").write_bytes(b"%PDF-variant")
    page = env.browser.get("/por-enviar")[2]
    assert page.count("Sin CV hecho para esta vacante · se subirá Program-Regulated.pdf") == 3 and "Sin CV</p>" not in page


def test_one_confirm_prepares_three_roles_with_one_key_read_and_no_contact_name(batch, monkeypatch, stub_credential_store):
    env, keys = batch
    b = env.browser
    assert b.get("/por-enviar", cookie=False)[0] == 403
    page = b.get("/por-enviar")[2]
    assert page.count("Sin borrador") == 3 and page.count("Sin CV") == 3 and "Preparar borradores con Claude (3)" in page
    # The extension sentence is marked browser-only; Hunter's window shows «Llenar en Hunter» in its place.
    assert ("Greenhouse<span data-solo-navegador> · empareja la extensión en Prellenado para llenarlo.</span>"
            "<span data-solo-ventana> · ábrelo con «Llenar en Hunter».</span>") in page and "2 personas" in page  # Example Co has Rosa and Mario
    text, token = review(b)
    assert "Revisar antes de preparar 3 vacantes" in text and "Anthropic" in text
    # One role: the cv use's typical 8000 in and 3000 out tokens at claude-opus-5-5 prices (US$0.092) plus the
    # borradores use's 12000 and 4000 at claude-sonnet-5-5 prices (US$0.064); 3 × 0.156 = 0.468, rounded up.
    assert "Costo estimado: <b>US$0.47</b>" in text
    assert text.count("Petición completa · CV para la vacante") == 3 and reads(stub_credential_store) == []
    assert text.count("Tu CV maestro (una vez") == 1 and "Built a capacity model in SQL" in text
    api = FakeApi()
    monkeypatch.setattr(drafting.coach, "call_api", api)
    assert b.post("/por-enviar/redactar", dict(csrf=b.csrf(), revision=token))[0] == 303  # unconfirmed
    assert api.requests == [] and reads(stub_credential_store) == []
    lote = confirm(env, token)
    assert len(api.requests) == 6 and drafts_of(env, keys) == [1, 1, 1] and drafts_of(env, keys, "cv") == [1, 1, 1]
    assert len(reads(stub_credential_store)) == 1
    assert outcomes(lote) == {k: {"cv": "saved", "nota": "saved"} for k in keys}
    assert not any(name in sent for name in NAMES for sent, _ in api.requests)
    page = b.get("/por-enviar")[2]
    assert page.count("Por revisar") >= 6 and "Lote terminado: 6 borradores guardados." in page and "Gastaste" in page
    role = b.get("/vacante?k=" + urllib.parse.quote(keys[0], safe=""))[2]
    assert "Cómo la preparó Hunter (1 vez)" in role and "<code>cv_gen.draft</code>" in role


def test_por_enviar_reads_as_rows_with_what_is_missing_and_the_batch_action_in_the_head(batch):
    env, keys = batch
    page = env.browser.get("/por-enviar")[2].split("<main")[1].split("</main>")[0]
    head = page.split("<div class=head>")[1].split("</div></div>")[0]
    assert "<button class=p>Preparar borradores con Claude (3)</button>" in head and 'action=/por-enviar/revisar' in head
    rows = re.findall(r'<div class=po-row><span class="score[^"]*">.*?</span><div class=po-main><a href="/vacante\?k=[^"]+">'
                      r'([^<]+)</a><p>([^<]+)</p></div><div class=po-go><a class="btn t" href="([^"]+)">([^<]+)</a>', page)
    assert len(rows) == 3
    for name, falta, href, step in rows:
        assert falta.startswith("Falta: CV · borrador")
        assert step == "Preparar CV" and href.startswith("/cv?k=")
    assert any("2 conocidos" in falta for _, falta, _, _ in rows)  # Example Co has Rosa and Mario
    # the state of every step stays one tap away, under its row
    assert page.count("<details class=\"tap po-more\"><summary>Ver el estado de cada paso</summary>") == 3
    assert page.count("<h3>Preparar") == 0 and "Revisar lo que se enviará" not in page


def test_a_failing_role_shows_its_cause_while_the_others_save(batch, monkeypatch):
    env, keys = batch
    b = env.browser
    _, token = review(b)
    # DemoOrg's role: Por enviar sorts by company, so the batch runs it first and both roles after it must still run.
    monkeypatch.setattr(drafting.coach, "call_api", FakeApi(fail_for="Head of Operations"))
    lote = confirm(env, token)
    assert drafts_of(env, keys) == [1, 1, 0] and drafts_of(env, keys, "cv") == [1, 1, 0]
    failed = [k for k, r in outcomes(lote).items() if r == {"cv": "error", "nota": "error"}]
    assert failed == [keys[2]] and lote["order"][0] == keys[2]
    assert "No pude conectar" in lote["results"][failed[0]]["steps"]["nota"]["error"]
    page = b.get("/por-enviar")[2]
    assert page.count("No pude redactar: No pude consultar Claude. No pude conectar con Claude.") == 2  # CV and note
    assert "y 2 sin guardar (la causa está en su fila)" in page


def test_a_role_that_cannot_go_is_listed_apart_and_the_others_still_run(batch, monkeypatch):
    env, keys = batch
    b = env.browser
    long_role = app_core.find_row(keys[1], env.targets)
    with open(long_role["jd_path"], "a", encoding="utf-8") as jd:
        jd.write("x" * drafting.MAX_SOURCE)  # past the longest description a request may carry
    text, token = review(b)
    assert "Revisar antes de preparar 2 vacantes" in text and "No entran: " in text
    assert f"{long_role['company']} · {long_role['title']}: La vacante es demasiado larga" in text
    api = FakeApi()
    monkeypatch.setattr(drafting.coach, "call_api", api)
    lote = confirm(env, token)
    assert len(api.requests) == 4 and sorted(lote["results"]) == sorted(k for k in keys if k != keys[1])
    assert drafts_of(env, keys) == [1, 0, 1]


def test_a_reply_its_gate_refuses_saves_nothing_for_that_step_and_says_so(batch, monkeypatch):
    env, keys = batch
    b = env.browser
    _, token = review(b)
    invented = {**CV, "summary": "Led a team of 40 engineers at Initech."}
    monkeypatch.setattr(drafting.coach, "call_api", FakeApi(replies={"cv": invented}))
    lote = confirm(env, token)
    assert outcomes(lote) == {k: {"cv": "gate", "nota": "saved"} for k in keys}
    assert drafts_of(env, keys, "cv") == [0, 0, 0] and drafts_of(env, keys) == [1, 1, 1]
    assert b.get("/por-enviar")[2].count("no guardé ese CV. El detalle está en la vacante.") == 3


def test_a_note_with_an_untraced_sentence_is_saved_with_its_mark_and_its_row_says_so(batch, monkeypatch):
    # Intent: a note failing its gate is saved with its marks and only its approval is refused (tests/test_caso.py).
    env, keys = batch
    b = env.browser
    _, token = review(b)
    untraced = {**NOTE, "cover_note": [*NOTE["cover_note"],
                                       {"source": "M4", "text": "I also led a team of 40 engineers at Initech."}]}
    monkeypatch.setattr(drafting.coach, "call_api", FakeApi(replies={"application": untraced}))
    lote = confirm(env, token)
    assert outcomes(lote) == {k: {"cv": "saved", "nota": "marked"} for k in keys} and drafts_of(env, keys) == [1, 1, 1]
    page = b.get("/por-enviar")[2]
    assert ("Lote terminado: 6 borradores guardados (3 notas con afirmaciones sin respaldo que corregir antes de "
            "aprobar). Gastaste") in page
    assert page.count("Por revisar · 1 afirmación sin respaldo") == 3


def test_a_daily_budget_too_small_for_one_role_reads_no_key_and_each_step_says_why(batch, monkeypatch,
                                                                                  stub_credential_store):
    env, keys = batch
    b = env.browser
    sr.set_daily_budget(0.10)  # below one role's worst case: the CV's 8000-token output ceiling alone is US$0.16
    text, token = review(b)
    assert "Con lo que queda hoy no cabe ninguna vacante" in text
    api = FakeApi()
    monkeypatch.setattr(drafting.coach, "call_api", api)
    lote = confirm(env, token)
    assert api.requests == [] and reads(stub_credential_store) == []
    assert outcomes(lote) == {k: {"cv": "budget", "nota": "budget"} for k in keys} and lote["spent"] == 0
    assert b.get("/por-enviar")[2].count("No pude redactar: El presupuesto diario no alcanza") == 6


def test_stale_review_and_missing_key_start_nothing(batch, monkeypatch, stub_credential_store):
    env, keys = batch
    b = env.browser
    _, token = review(b)
    api = FakeApi()
    monkeypatch.setattr(drafting.coach, "call_api", api)
    b.post("/por-enviar/redactar", dict(csrf=b.csrf(), revision="old", confirmo="si"))
    assert "venció" in b.get("/por-enviar")[2] and api.requests == []


def test_known_people_get_one_message_each_and_receipts_hold_only_fingerprints(batch, monkeypatch):
    env, keys = batch
    b = env.browser
    url = "/por-enviar/conocidos?k=" + urllib.parse.quote(keys[0], safe="")
    page = b.get(url)[2]
    assert "Hola Rosa, " in page and "Hola Mario, " in page and page.count("id=msg-") == 2 and page.count("readonly>Hola") == 2
    fps = re.findall(r'name="huella" value="([0-9a-f]{24})"', page)
    assert sorted(fps) == sorted(referrals.fingerprint(n, "Example Co") for n in ("Rosa Quintero", "Mario Vela"))
    for fp in fps:
        assert b.post("/por-enviar/enviado", dict(csrf=b.csrf(), k=keys[0], huella=fp))[0] == 303
    assert sorted(outreach.asked_contacts(keys[0])) == sorted(fps)
    assert {r[0] for r in _db(env, "SELECT fp FROM outreach_contacts")} == set(fps)
    stored = str(_db(env, "SELECT * FROM outreach")) + str(_db(env, "SELECT * FROM outreach_contacts"))
    assert not any(name in stored for name in NAMES)
    page = b.get(url)[2]
    assert page.count("✓ Enviado el") == 2 and "¿Lo enviaste?" not in page
    assert b.post("/por-enviar/enviado", dict(csrf=b.csrf(), k=keys[0], huella="0" * 24))[0] == 303
    assert len(_db(env, "SELECT * FROM outreach_contacts")) == 2  # an unknown person is refused


def test_next_role_link_goes_to_the_next_draft_to_review(batch, monkeypatch):
    env, keys = batch
    b = env.browser
    _, token = review(b)
    monkeypatch.setattr(drafting.coach, "call_api", FakeApi())
    confirm(env, token)
    first = "/borrador?k=" + urllib.parse.quote(keys[0], safe="")
    assert "Siguiente vacante" in b.get(first)[2]
    status, headers, _ = b.get("/por-enviar/siguiente?k=" + urllib.parse.quote(keys[0], safe=""))
    assert status == 303 and headers["Location"].startswith("/borrador?k=") and keys[0] not in urllib.parse.unquote(headers["Location"])


def test_per_person_receipt_survives_a_prior_first_ask(env):
    # outreach keeps one referral row per vacancy; the second person must still be remembered.
    from tooling import pipeline_db as db
    con = db.connect()
    con.execute("INSERT INTO opportunities(key,company,title,status) VALUES('k','Example Co','Role','To Apply')")
    db.commit_back(con)
    assert outreach.confirm("k", "referral", "", "", "sent", TODAY, fp="a" * 24) is True
    assert outreach.confirm("k", "referral", "", "", "sent", TODAY, fp="a" * 24) is False
    assert outreach.confirm("k", "referral", "", "", "sent", TODAY, fp="b" * 24) is True
    assert sorted(outreach.asked_contacts("k")) == ["a" * 24, "b" * 24]


def test_the_key_is_read_in_the_worker_not_the_request_thread(batch, monkeypatch):
    # llm-2: the POST runs under the app lock and the Keychain can wait on a dialog, so the read moved to the worker.
    env, keys = batch
    b = env.browser
    _, token = review(b)
    depths = []
    real = providers.api_key

    def watching(provider, keychain=None):
        lock = env.app.lock
        depths.append(lock.depth if lock.owner == threading.get_ident() else 0)
        return real(provider, keychain)

    monkeypatch.setattr(providers, "api_key", watching)
    monkeypatch.setattr(drafting.coach, "call_api", FakeApi())
    confirm(env, token)
    assert depths == [0], "the key was read under the app lock, in the request thread"


def test_a_missing_key_is_one_read_for_the_whole_batch(batch, monkeypatch):
    # A missing or locked Keychain must not mean one read (one dialog, one wait) per role.
    env, keys = batch
    b = env.browser
    _, token = review(b)
    calls = []

    def no_key(provider, keychain=None):
        calls.append(provider)
        raise drafting.coach.NoKey("Falta tu clave de Anthropic en el Llavero; guárdala desde Mi perfil.")

    monkeypatch.setattr(providers, "api_key", no_key)
    monkeypatch.setattr(drafting.coach, "call_api", FakeApi())
    lote = confirm(env, token)
    assert len(calls) == 1, "each role read the Keychain again"
    assert len(lote["results"]) == 3
    assert all("Llavero" in s["error"] for r in lote["results"].values() for s in r["steps"].values())
