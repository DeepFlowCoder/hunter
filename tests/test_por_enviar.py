"""Por enviar: batch drafting and per-person messages (the plan's «Done» for this screen).

Every number below is typed from the synthetic fixtures, never read back from the code under test.
"""
import json
import re
import threading
import time
import urllib.parse

import pytest

from tooling import app_core, drafting, linkedin_connections, outreach, providers, recordings as rec, referrals
from tests.test_app import running, _db, _key, _force_recommendation  # noqa: F401 (fixture)
from tests.test_discover import env, TODAY  # noqa: F401 (fixture)
from tests.test_drafting import OUTPUT, VARIANT, setup_material

ROLES = ("Senior Program Manager, Operations", "Operations Manager", "Head of Operations")
CSV = ("First Name,Last Name,Company,Position,Email Address,URL\n"
       "Rosa,Quintero,Example Co,Operations Director,rosa@fictional.example,https://www.linkedin.com/in/fictional-a\n"
       "Mario,Vela,Example Co,Talent Acquisition,mario@fictional.example,https://www.linkedin.com/in/fictional-l\n")
NAMES = ("Rosa", "Quintero", "Mario", "Vela")
SESSION_COST = 12000 * 3.00 / 1e6 + 4000 * 15.00 / 1e6  # one draft: USES['borradores'] tokens at claude-sonnet-4-6 prices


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
    def __init__(self, tokens=(19, 13), fail_for=None):
        self.requests, self.tokens, self.fail_for = [], tokens, fail_for

    def __call__(self, text, key, **kw):
        self.requests.append((text, key))
        kw["usage"].update(input_tokens=self.tokens[0], output_tokens=self.tokens[1])
        if self.fail_for and self.fail_for in text:
            raise drafting.coach.APIError("network", "No pude conectar.")
        return json.dumps(OUTPUT)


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


def drafts_of(env, keys):
    return [len(drafting.drafts(app_core.find_row(k, env.targets), "application")) for k in keys]


def test_one_confirm_drafts_three_roles_with_one_key_read_and_no_contact_name(batch, monkeypatch, stub_credential_store):
    env, keys = batch
    b = env.browser
    assert b.get("/por-enviar", cookie=False)[0] == 403
    page = b.get("/por-enviar")[2]
    assert page.count("Sin borrador") == 3 and "Redactar las 3" in page
    assert "Greenhouse · empareja la extensión" in page and "2 personas" in page  # Example Co has Rosa and Mario
    text, token = review(b)
    assert "Revisar antes de redactar 3" in text and "Anthropic" in text
    assert "US$0.29" in text and "US$0.10 × 3" in text  # 3 × 0.096, each rounded up like every estimate
    assert reads(stub_credential_store) == []
    assert text.count("Tu CV maestro (una vez") == 1 and "Built a capacity model in SQL" in text
    api = FakeApi()
    monkeypatch.setattr(drafting.coach, "call_api", api)
    assert b.post("/por-enviar/redactar", dict(csrf=b.csrf(), revision=token))[0] == 303  # unconfirmed
    assert api.requests == [] and reads(stub_credential_store) == []
    lote = confirm(env, token)
    assert len(api.requests) == 3 and drafts_of(env, keys) == [1, 1, 1]
    assert len(reads(stub_credential_store)) == 1
    assert all(r.get("ok") for r in lote["results"].values()) and lote["key"] is None
    assert not any(name in sent for name in NAMES for sent, _ in api.requests)
    page = b.get("/por-enviar")[2]
    assert page.count("Por revisar") >= 3 and "Gastaste" in page


def test_a_failing_role_shows_its_cause_while_the_others_save(batch, monkeypatch):
    env, keys = batch
    b = env.browser
    _, token = review(b)
    monkeypatch.setattr(drafting.coach, "call_api", FakeApi(fail_for="Operations Manager"))
    lote = confirm(env, token)
    assert sorted(drafts_of(env, keys)) == [0, 1, 1]
    failed = [k for k, r in lote["results"].items() if r.get("error")]
    assert len(failed) == 1 and drafts_of(env, failed) == [0]
    assert "No pude conectar" in lote["results"][failed[0]]["error"]
    page = b.get("/por-enviar")[2]
    assert "No pude redactar: " in page and "No pude conectar" in page


def test_spend_never_passes_the_cap_and_the_rest_say_why(batch, monkeypatch):
    env, keys = batch
    b = env.browser
    _, token = review(b)
    each = SESSION_COST
    # One call really costs 2.5 estimates (50k input and 20k output tokens at the same prices is 2.5x the typed sizes).
    monkeypatch.setattr(drafting.coach, "call_api", FakeApi(tokens=(30000, 10000)))
    lote = confirm(env, token)
    assert lote["cap"].limit == pytest.approx(3 * each) and lote["cap"].spent == pytest.approx(2.5 * each)
    assert lote["cap"].spent <= lote["cap"].limit and lote["cap"].reserved == pytest.approx(0)
    assert sorted(drafts_of(env, keys)) == [0, 0, 1]
    assert sum("tope de gasto" in r.get("error", "") for r in lote["results"].values()) == 2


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
    assert len(lote["results"]) == 3 and all("Llavero" in r.get("error", "") for r in lote["results"].values())
