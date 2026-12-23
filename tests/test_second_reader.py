import io
import json
import urllib.parse
import urllib.error
import threading
from pathlib import Path

import pytest

from tooling import evaluator, gmail_alerts as gm, interview_coach as coach, recordings as rec, second_reader as sr, triage
from tooling import capture
from tooling import app_core, cards_html, failures, fit_ui, pipeline_db, providers
from tests.test_app import running, wait_reading, _db  # noqa: F401 (running is a fixture)
from tests.test_discover import env  # noqa: F401 (env is a fixture)
from tests.test_triage import make_profile

KEY = "synthetic-test-credential"
JD = ("# Delivery Lead — Fictional Co\n\n- **Source:** manual (board `app`, id `x`)\n- **URL:** https://example.com/jobs/1\n"
      "\n---\n\nWe are a SaaS company hiring a Senior Delivery Lead to run client-facing technical deployments "
      "of our platform.\nYou will own rollout programs end to end with enterprise customers.\n"
      "Remote within the Americas, any time zone from UTC-8 to UTC-3.\nMust have SQL and Python. Nice to have: Lean.\n")
ANSWER = {"profiles": [{"profile": "test", "confidence": "alta", "disqualifiers": [], "criteria": [
    {"criterion": "role", "points": 30, "quote": "run client-facing technical deployments of our platform", "why": "núcleo"},
    {"criterion": "strengths", "points": 25, "quote": "Must have SQL and Python", "why": "datos"},
    {"criterion": "level", "points": 15, "quote": "hiring a Senior Delivery Lead", "why": "nivel"},
    {"criterion": "learning", "points": 0, "quote": "", "why": "nada"},
    {"criterion": "sector", "points": 15, "quote": "We are a SaaS company", "why": "sector"}]}]}


class Store:
    def __init__(self, key=KEY):
        self.key, self.calls = key, []

    def get(self, account):
        self.calls.append(account)
        return self.key


def fake_api(calls, *, raw=None, usage=None):
    def api(text, key, **kw):
        calls.append((text, key, kw))
        kw["usage"].update(usage or {"input_tokens": 3000, "output_tokens": 400})
        return raw if raw is not None else json.dumps(ANSWER)
    return api


def score(caller=None, jd=JD, profiles=None, **kw):
    return triage.score_jd_multi(jd, company="Fictional Co", title="Delivery Lead", location="",
                                 profiles=profiles or [("test", make_profile())], role_key="role-1",
                                 caller=caller, **kw)


def ask(caller):
    return caller.ask("synthetic", ["test"], system=evaluator.SYSTEM, schema=evaluator.SCHEMA,
                      validate=evaluator._validate, via=evaluator.VIA)


@pytest.mark.parametrize("raw, stop", [("not json", None), (json.dumps({"profiles": {"test": []}}), None),
                                       (json.dumps({"profiles": [{"profile": "test", "reasons": [
                                           {"points": "ten", "quote": "x y z", "why": "w"}]}]}), None)])
def test_a_malformed_answer_saves_nothing_and_keeps_the_rules_score(raw, stop):
    calls = []
    caller = sr.Caller(keychain=Store(), api=fake_api(calls, raw=raw))

    res = score(caller)

    assert len(calls) == 1 and caller.summary() == {"calls": 1, "failed": 1, "key": "ok"}
    assert res["fit"]["status"] == "pending" and res["final_score"] == 47
    assert not (sr.DIR / "evaluacion").exists()
    use = sr.month_usage()
    assert use["calls"] == 1 and use["failed"] == 1 and use["input_tokens"] == 3000  # it was still billed
    assert json.loads((sr.DIR / "uso.jsonl").read_text())["error"]["kind"] == "invalid_response"
    assert not (Path(pipeline_db.DB).parent / failures.LOG_NAME).exists()  # a rejected answer is no code failure


def test_a_cut_or_refused_answer_is_an_error_but_its_tokens_are_counted():
    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    sent = []
    def opener(request, timeout):
        sent.append(json.loads(request.data))
        return Response(json.dumps({"stop_reason": "max_tokens", "usage": {"input_tokens": 7, "output_tokens": 9},
                                    "content": [{"type": "text", "text": "{\"profiles\": ["}]}).encode())

    usage = {}
    with pytest.raises(ValueError):
        coach.call_api("text", KEY, opener, schema=evaluator.SCHEMA, model=sr.MODEL, usage=usage)
    assert usage == {"input_tokens": 7, "output_tokens": 9}
    assert sent[0]["model"] == "claude-haiku-5-5" and sent[0]["output_config"]["format"]["schema"] == evaluator.SCHEMA
    sent.clear()  # without a model, drafting and coaching keep theirs
    with pytest.raises(ValueError):
        coach.call_api("text", KEY, opener, schema=evaluator.SCHEMA)
    assert sent[0]["model"] == rec.MODEL


def test_without_a_key_everything_works_as_before(stub_credential_store):
    calls = []
    caller = sr.Caller(api=fake_api(calls))  # the real Keychain path, served by the test stub

    res = score(caller)
    score(caller)

    assert calls == [] and res["final_score"] == 47 and res["fit"]["status"] == "pending"
    reads = stub_credential_store.calls()
    assert len(reads) == 1 and reads[0][:5] == ["find-generic-password", "-s", rec.KEYCHAIN_SERVICE, "-a",
                                                rec.KEYCHAIN_ACCOUNT]
    assert caller.summary() == {"calls": 0, "failed": 0, "key": "missing"}
    assert sr.key_status()[0] == "missing" and fit_ui.chip(res, "role-1") == "Puntaje por reglas"


def test_month_usage_estimates_spend_per_model():
    sr._log_usage({"input_tokens": 1_000_000, "output_tokens": 200_000}, "claude-haiku-5-5", True, via="evaluador")
    sr._log_usage({"input_tokens": 10, "output_tokens": 0}, "claude-made-up", False, via="evaluador")
    sr._log_usage({}, "claude-haiku-5-5", True, via="evaluador")  # every attempted call counts, even without usage

    use = sr.month_usage()

    assert use["calls"] == 3 and use["failed"] == 1 and use["input_tokens"] == 1_000_010
    assert use["usd"] == pytest.approx(0.10 + 0.10) and use["unpriced"] == ["claude-made-up"]
    assert sr.month_usage("1999-01")["calls"] == 0


def test_daily_reads_once_and_reports_the_spend(env):
    from tooling import discover
    from tests.test_discover import fake_client, TODAY
    discover.run(env.targets, client=fake_client(), today=TODAY)
    calls = []
    def api(text, key, **kw):
        calls.append(text)
        kw["usage"].update({"input_tokens": 100, "output_tokens": 10})
        return json.dumps({"profiles": []})
    profiles = [("test", make_profile())]

    first = triage.run_daily(profiles, caller=sr.Caller(keychain=Store(), api=api))
    second = triage.run_daily(profiles, caller=sr.Caller(keychain=Store(), api=api))

    assert first["second_reader"]["calls"] == len(calls) > 0
    assert second["second_reader"] == {"calls": 0, "failed": 0, "key": None}  # all cached: no key read
    assert all("Empresa:" in text and "PERFIL test" in text for text in calls)


@pytest.mark.parametrize("status, kind, message", [
    (400, "invalid_request_error", "max_tokens: expected positive integer"),
    (401, "authentication_error", "invalid x-api-key"),
    (429, "rate_limit_error", "Too many requests"),
    (529, "overloaded_error", "Overloaded"),
])
def test_http_failure_is_logged_without_usage_and_shown_in_profile(status, kind, message):
    def opener(request, timeout):
        body = json.dumps({"error": {"type": kind, "message": message}}).encode()
        raise urllib.error.HTTPError(request.full_url, status, "error", {}, io.BytesIO(body))

    def api(text, key, **kw):
        return coach.call_api(text, key, opener, **kw)

    caller = sr.Caller(keychain=Store(), api=api)
    assert score(caller)["final_score"] == 47
    entry = json.loads((sr.DIR / "uso.jsonl").read_text())
    assert entry["ok"] is False and entry["input_tokens"] == 0
    assert entry["error"]["status"] == status
    assert entry["error"]["type"] == kind and entry["error"]["message"] == message
    assert KEY not in json.dumps(entry) and "Empresa:" not in json.dumps(entry)
    assert "Último error" in cards_html.second_box_html("csrf")
    assert str(status) in cards_html.second_box_html("csrf")


@pytest.mark.parametrize("failure, kind", [(TimeoutError("private connection detail"), "timeout"),
    (urllib.error.URLError(TimeoutError("private connection detail")), "timeout"),
    (urllib.error.URLError("private connection detail"), "network"),
    (OSError("private connection detail"), "network")])
def test_network_failures_are_logged_without_private_exception_text(failure, kind):
    def opener(request, timeout):
        raise failure
    caller = sr.Caller(keychain=Store(), api=lambda text, key, **kw: coach.call_api(text, key, opener, **kw))
    assert score(caller)["final_score"] == 47
    entry = json.loads((sr.DIR / "uso.jsonl").read_text())
    assert entry["error"]["kind"] == kind and entry["ok"] is False
    assert "private connection detail" not in json.dumps(entry)
    assert not (sr.DIR / "evaluacion").exists()


def test_a_transport_called_without_an_argument_leaves_its_trace_and_the_rules_stand_in(monkeypatch):
    """Bug guard: a transport called without an argument it requires raised a TypeError that the evaluation logged as
    «El modelo devolvió una lectura inválida.» with no trace; it is Hunter's own failure, kept in the failure log."""
    sr.set_selection("calificacion", "deepseek", "deepseek-flash")

    def transport(text, key, opener=None, *, reasoning, **kw):  # an argument no caller sends
        pytest.fail("a transport missing an argument never runs")
    monkeypatch.setattr(providers, "_call_deepseek", transport)
    caller = sr.Caller(keychain=Store())

    res = score(caller)

    assert res["final_score"] == 47 and res["fit"]["status"] == "pending" and not (sr.DIR / "evaluacion").exists()
    assert caller.summary() == {"calls": 1, "failed": 1, "key": "ok"}
    entry = json.loads((sr.DIR / "uso.jsonl").read_text())
    assert entry["ok"] is False and entry["provider"] == "deepseek" and entry["error"]["kind"] == "internal"
    log = (Path(pipeline_db.DB).parent / failures.LOG_NAME).read_text(encoding="utf-8")
    assert "[model call evaluador]" in log and "missing 1 required keyword-only argument: 'reasoning'" in log
    box = cards_html.second_box_html("csrf")
    assert ("Hunter falló antes de recibir la lectura. Por ahora cuenta el puntaje de reglas. La falla quedó anotada "
            "en el registro de Hunter.") in box
    assert "no se pudo usar" not in box and "lectura inválida" not in box
    assert caller.unanswered() == "Hunter falló antes de recibir la lectura."


def test_server_echoes_never_save_credentials_or_vacancy_text():
    def opener(request, timeout):
        body = json.dumps({"error": {"type": "invalid_request_error",
            "message": f"invalid value {KEY}: RUN CLIENT-FACING TECHNICAL DEPLOYMENTS HP"},
            "request": json.loads(request.data)}).encode()
        raise urllib.error.HTTPError(request.full_url, 400, KEY, {}, io.BytesIO(body))
    caller = sr.Caller(keychain=Store(), api=lambda text, key, **kw: coach.call_api(text, key, opener, **kw))
    score(caller, jd=JD + " HP")
    for path in (sr.DIR / "uso.jsonl", sr.DIR / "estado.json"):
        saved = path.read_text()
        assert KEY not in saved and "CLIENT-FACING" not in saved and "DEPLOYMENTS" not in saved and "HP" not in saved
        assert "invalid_request_error" in saved and "400" in saved


def test_messages_contract_and_valid_response_are_cached():
    def opener(request, timeout):
        payload = json.loads(request.data)
        assert request.full_url == "https://api.anthropic.com/v1/messages"
        assert request.method == "POST" and timeout == 30
        headers = {k.lower(): v for k, v in request.header_items()}
        assert headers == {"content-type": "application/json", "x-api-key": KEY,
                           "anthropic-version": "2023-06-01"}
        assert payload["model"] == "claude-haiku-5-5" and payload["max_tokens"] == 8000
        assert payload["output_config"] == {"format": {"type": "json_schema", "schema": evaluator.SCHEMA}}
        assert payload["messages"][0]["role"] == "user" and payload["system"] == evaluator.SYSTEM
        return io.BytesIO(json.dumps({"stop_reason": "end_turn", "usage": {"input_tokens": 7, "output_tokens": 9},
            "content": [{"type": "thinking", "thinking": "synthetic"}, {"type": "text",
            "text": json.dumps(ANSWER)}]}).encode())
    caller = sr.Caller(keychain=Store(), api=lambda text, key, **kw: coach.call_api(text, key, opener, **kw))
    assert score(caller)["fit"]["status"] == score()["fit"]["status"] == "ok"
    assert sr.month_usage()["calls"] == 1 and sr.month_usage()["failed"] == 0
    assert sr.month_usage()["input_tokens"] == 7


def test_two_consecutive_failures_stop_spending_but_success_resets_the_streak():
    outcomes = iter([ValueError("bad"), json.dumps({"profiles": []}), ValueError("bad"), ValueError("bad")])
    def api(text, key, **kw):
        value = next(outcomes)
        if isinstance(value, Exception):
            raise value
        return value
    caller = sr.Caller(keychain=Store(), api=api)
    for i in range(7):
        ask(caller)
    assert caller.calls == 4 and caller.failed == 3
    assert sr.month_usage()["calls"] == 4


def _daily_env(env):
    from tooling import discover, pipeline_db
    from tests.test_discover import fake_client, TODAY
    discover.run(env.targets, client=fake_client(), today=TODAY)
    paths = [Path(triage.OPPS_DIR) / folder / "JD.md" for folder in pipeline_db.load_fmap().values()]
    assert len(paths) > 2
    for path in paths:
        path.write_text(JD)
    return paths


def test_daily_stops_after_two_failures_and_scores_remaining_with_rules(env):
    _daily_env(env)
    def opener(request, timeout):
        assert timeout <= 30
        raise TimeoutError()
    caller = sr.Caller(keychain=Store(), api=lambda text, key, **kw: coach.call_api(text, key, opener, **kw))
    result = triage.run_daily([("test", make_profile())], caller=caller)
    assert len(result["scored"]) > 2 and caller.calls == caller.failed == 2
    assert all("second_reader" not in [d["name"] for d in row["result"]["deltas"]]
               for row in result["scored"])
    assert sr.month_usage()["failed"] == 2


def test_daily_network_releases_lock_and_preserves_concurrent_edits(env, tmp_path):
    from tooling import pipeline_db
    from tooling.process_lock import ProcessLock
    paths = _daily_env(env)
    lock = ProcessLock(str(tmp_path / "app.lock"))
    changed = threading.Event()
    def concurrent_edit():
        with lock:
            con = pipeline_db.connect()
            con.execute("UPDATE opportunities SET rec='APPLY (overridden)', cv_variant='manual', cv_variant_manual=1")
            con.execute("INSERT INTO opportunities(key,title) VALUES ('concurrent-capture','New capture')")
            pipeline_db.commit_back(con)
            for path in paths:
                path.write_text("Unrelated position")
            changed.set()
    def api(text, key, **kw):
        assert lock.depth == 0
        if not changed.is_set():
            worker = threading.Thread(target=concurrent_edit, daemon=True)
            worker.start()
            worker.join(timeout=2)
        assert changed.is_set(), "the app lock blocked a concurrent capture"
        quote = "run client-facing technical deployments of our platform"  # a line of the posting before the edit
        grades = [{"criterion": name, "points": 10, "quote": quote, "why": "x"} for name in ("role", "strengths", "level")]
        grades += [{"criterion": name, "points": 0, "quote": "", "why": "x"} for name in ("learning", "sector")]
        return json.dumps({"profiles": [{"profile": "test", "confidence": "alta", "criteria": grades,
                                         "disqualifiers": [], "place": "", "pay": ""}]})
    result = triage.run_daily([("test", make_profile())], caller=sr.Caller(keychain=Store(), api=api), lock=lock)
    assert changed.is_set()
    assert result["scored"]
    states = []
    for row in result["scored"]:  # a reading bought for the old text never counts on the edited posting
        res = row["result"]
        states.append(res["fit"]["status"])
        assert res["final_score"] == res["rules_score"]  # the rules stand in; nobody is zeroed by a reading
        if res["fit"]["status"] == "no_evidence":  # read after the edit: every quote is checked against the new text and fails
            assert res["fit"]["dropped"]
        else:  # the first role was read before the edit: its answer is for other text
            assert res["fit"]["status"] == "pending"
    assert "pending" in states
    with lock:
        con = pipeline_db.connect()
        assert con.execute("SELECT title FROM opportunities WHERE key='concurrent-capture'").fetchone() == ("New capture",)
        assert con.execute("SELECT COUNT(*) FROM opportunities WHERE rec='APPLY (overridden)' AND cv_variant='manual'").fetchone()[0] == len(result["scored"])
        con.close()


def test_capture_saves_rules_before_short_llm_call_outside_lock(env, monkeypatch, tmp_path):
    from tooling import discover
    from tooling.process_lock import ProcessLock
    from tests.test_discover import fake_client, TODAY
    lock = ProcessLock(str(tmp_path / "app.lock"))
    seen = []
    def api(text, key, **kw):
        assert lock.depth == 0
        rows = app_core.db_rows("SELECT score, rec FROM opportunities")
        assert len(rows) == 1 and rows[0]["score"] is not None and rows[0]["rec"]
        seen.append(rows[0]["score"])
        raise coach.APIError("timeout", "Se agotó el tiempo de espera.")
    monkeypatch.setattr(coach, "api_key", lambda store: KEY)
    monkeypatch.setattr(coach, "call_api", api)
    role = discover.Role("manual", "Fictional Co", "app", "x", "Delivery Lead", description=JD)
    monkeypatch.setattr(capture, "resolve", lambda *a, **kw: (role, "text"))
    key = app_core.capture_one({"texto": JD}, [("test", make_profile())], targets_path=env.targets,
                          http=fake_client(), lock=lock, today=TODAY)
    assert len(seen) == 1
    assert app_core.find_row(key, env.targets)["score"] == seen[0]
    assert sr.month_usage()["failed"] == 1


@pytest.mark.parametrize("route", ["/capturar", "/pegar"])
def test_http_intake_does_not_retain_dispatch_lock_during_llm(running, monkeypatch, route):
    from tooling import discover
    seen, depths, called = [], [], threading.Event()
    def api(text, key, **kw):
        depths.append(running.app.lock.depth)
        seen.append(text)
        called.set()
        return json.dumps({"profiles": []})
    monkeypatch.setattr(coach, "api_key", lambda store: KEY)
    monkeypatch.setattr(coach, "call_api", api)
    role = discover.Role("manual", "Fictional Co", "app", "x", "Delivery Lead", description=JD)
    monkeypatch.setattr(capture, "resolve", lambda *a, **kw: (role, "text"))
    b = running.browser
    form = {"texto": JD, "jd": JD, "k": "https://www.linkedin.com/jobs/view/4100000004/", "csrf": b.csrf()}
    assert b.post(route, form)[0] == 303
    assert called.wait(10)  # no polling of /claude (it takes the lock) while the worker checks the depth
    wait_reading(b)
    assert len(seen) == 1 and depths == [0]
    # The handler that answered the last /claude writes its 303 inside the lock and leaves it a moment later,
    # so reading the depth here races it. Waiting on the lock orders this check after that handler; the bound
    # turns a lock some thread kept into a failure instead of a hung run.
    lock = running.app.lock
    assert lock.thread.acquire(timeout=10), "a thread kept the app lock after the reading"
    try:
        assert lock.depth == 0
    finally:
        lock.thread.release()


def test_search_keeps_serving_profile_during_failed_llm_calls(running, monkeypatch):
    calls = []
    transport = coach.call_api
    def opener(request, timeout):
        assert running.app.lock.depth == 0
        assert running.browser.get("/ajustes/claude")[0] == 200
        calls.append(request)
        raise TimeoutError()
    monkeypatch.setattr(coach, "api_key", lambda store: KEY)
    monkeypatch.setattr(coach, "call_api", lambda text, key, **kw: transport(text, key, opener, **kw))
    running.app.search._run()
    assert len(calls) == 2
    assert not running.app.search.status["running"]
    assert running.app.search.status["lines"][-1][0] == "Puntaje"
    page = running.browser.get("/ajustes/claude")[2]
    assert "Último error" in page and "Anthropic tardó demasiado" in page


def test_vacante_and_perfil_show_the_evaluation_quotes_spend_and_switch(running, stub_credential_store, monkeypatch):
    from tooling import evaluator
    b = running.browser
    k = "https://www.linkedin.com/jobs/view/4100000004/"
    rec.gmail_alerts.Keychain(service=rec.KEYCHAIN_SERVICE).set(rec.KEYCHAIN_ACCOUNT, KEY)
    calls = []
    jd = ("We are a SaaS marketplace hiring a program manager to run client-facing technical deployments of our "
          "platform. Remote within the Americas. SQL and Python.")
    answer = {"profiles": [{"profile": "test", "confidence": "alta", "disqualifiers": [], "criteria": [
        {"criterion": "role", "points": 30, "quote": "run client-facing technical deployments of our platform", "why": "núcleo"},
        {"criterion": "strengths", "points": 12.5, "quote": "SQL and Python", "why": "datos"},
        {"criterion": "level", "points": 15, "quote": "fully remote with equity and a four day week", "why": "inventada"},
        {"criterion": "learning", "points": 0, "quote": "", "why": "nada"},
        {"criterion": "sector", "points": 0, "quote": "", "why": "nada"}]}]}
    def api(text, key, **kw):
        calls.append((text, key, kw))
        kw["usage"].update(input_tokens=3000, output_tokens=400)
        return json.dumps(answer)
    monkeypatch.setattr(sr.coach, "call_api", api)

    status, hdrs, _ = b.post("/pegar", {"csrf": b.csrf(), "k": k, "jd": jd})
    wait_reading(b)

    assert status == 303 and len(calls) == 1 and calls[0][1] == KEY and calls[0][2]["system"] == evaluator.SYSTEM
    reads = len(stub_credential_store.calls())
    page = b.get(hdrs["Location"])[2]
    assert "Cómo leyó la vacante" in page and "Leída por Claude" in page
    assert "Cita de la vacante: «run client-facing technical deployments of our platform»" in page
    assert "Descartadas, no cuentan" in page and "la cita no aparece en la vacante" in page
    # role 30 + strengths 25 * .5; the invented level quote counts 0
    assert _db(running, "SELECT score FROM opportunities WHERE key=?", (k,))[0][0] == 42  # 42.5 rounds down
    b.get("/decidir")
    b.get(hdrs["Location"])
    assert len(calls) == 1 and len(stub_credential_store.calls()) == reads  # views never call nor read the key

    perfil = b.get("/ajustes/claude")[2]
    assert "<b>Encendida.</b>" in perfil and "revisión de entrevistas): 1 consulta" in perfil
    assert "gasto estimado <b>US$0.01</b>" in perfil
    assert "nunca tu CV, contactos, notas ni grabaciones" in perfil
    assert b.post("/perfil/segundo-lector", {"estado": "off"})[0] == 403  # CSRF still required
    assert b.post("/perfil/segundo-lector", {"csrf": b.csrf("/perfil"), "estado": "off"})[0] == 303
    assert "<b>Apagada.</b>" in b.get("/ajustes/claude")[2] and not sr.enabled()
    page = b.get("/vacante?k=" + urllib.parse.quote(k, safe=""))[2]
    assert "Puntaje por reglas" in page and "Leída por Claude" not in page

def test_the_key_is_read_outside_the_lock(env, tmp_path):
    # llm-2: a locked Keychain can wait on a dialog; the read never happens under the app lock.
    from tooling.process_lock import ProcessLock
    _daily_env(env)
    lock = ProcessLock(str(tmp_path / "app.lock"))

    class GuardedStore(Store):
        def get(self, account):
            assert lock.depth == 0 or lock.owner != threading.get_ident(), "the key was read under the app lock"
            return super().get(account)

    calls = []
    caller = sr.Caller(keychain=GuardedStore(), api=fake_api(calls), lock=lock)
    answer = ask(caller)
    assert answer and answer["test"]["confidence"] == "alta"
    assert calls, "the model was never asked"


def test_a_keychain_timeout_releases_the_reservation(env, tmp_path):
    # llm-2: a timed-out read becomes the could-not-read-the-key error and frees the budget reservation.
    from tooling.process_lock import ProcessLock
    _daily_env(env)
    lock = ProcessLock(str(tmp_path / "app.lock"))
    depths = []

    class StalledStore(Store):
        def get(self, account):
            depths.append(lock.depth if lock.owner == threading.get_ident() else 0)
            raise gm.GmailError("Keychain timed out (a locked Keychain?)")

    caller = sr.Caller(keychain=StalledStore(), api=fake_api([]), lock=lock)
    assert ask(caller) is None
    assert depths == [0], "the key was read under the app lock"
    assert caller.summary()["key"] == "error"
    assert sr.daily_usage()["reserved_usd"] == 0, "the reservation outlived the failed key read"
