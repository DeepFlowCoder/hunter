"""The evaluator: Claude grades five criteria with quotes, code verifies the quotes and adds the points.

Intent: Claude gives each vacancy its full score, with quotes the code verifies, and the person picks the model, their own
Claude subscription included (the approved plan for the evaluator). Every model answer here is a typed fixture; no network."""
import io
import json
from pathlib import Path

import pytest

from tooling import app_core, cards_html, claude_code, evaluator, failures, fit_ui, pipeline_db, providers
from tooling import second_reader as sr, triage
from tests import claude_standin
from tests.test_second_reader import Store
from tests.test_triage import make_profile

JD = ("We are hiring a Program Manager to lead continuous improvement programs across operations. "
      "You will analyze data with SQL and Python and answer support tickets on weekends. "
      "Our fintech team of 40 people is looking for a senior hire. Remote US.")
LISTS = {"do": ["lead programs"], "avoid": ["support tickets"], "strengths": ["lean", "sql"], "learn": ["python"]}
GOOD = [
    {"criterion": "role", "points": 30, "quote": "lead continuous improvement programs across operations",
     "why": "Es el núcleo del puesto."},
    {"criterion": "strengths", "points": 12.5, "quote": "analyze data with SQL and Python", "why": "Usa SQL."},
    {"criterion": "level", "points": 15, "quote": "looking for a senior hire", "why": "Pide senior."},
    {"criterion": "learning", "points": 0, "quote": "", "why": "No habla de aprender."},
    {"criterion": "sector", "points": 7.5, "quote": "Our fintech team of 40 people", "why": "Es fintech."}]


def profile(**kw):
    prof = make_profile()
    prof["deltas"]["brands"] = []
    prof["fit"] = {**LISTS}
    prof.update(kw)
    return prof


def answer(criteria=GOOD, disqualifiers=(), confidence="alta", name="test", place="Remote US", pay=""):
    return {"profiles": [{"profile": name, "confidence": confidence, "criteria": list(criteria),
                          "disqualifiers": list(disqualifiers), "place": place, "pay": pay}]}


def fake_api(calls, raw=None):
    def api(text, key, **kw):
        calls.append((text, key, kw))
        kw["usage"].update({"input_tokens": 3700, "output_tokens": 900})
        return json.dumps(raw if raw is not None else answer())
    return api


def score(caller=None, profiles=None, location="Remote US", jd=JD, **kw):
    return triage.score_jd_multi(jd, company="Fictional Co", title="Program Manager", location=location,
                                 profiles=profiles or [("test", profile())], role_key="role-1", caller=caller, **kw)


def test_the_score_is_the_verified_criteria_added_up_and_the_thresholds_decide(stub_credential_store):
    calls = []
    res = score(sr.Caller(keychain=Store(), api=fake_api(calls)))

    # role 30 (alto) + strengths 25 * .5 + level 15 (alto) + learning 0 + sector 15 * .5
    assert res["final_score"] == 30 + 12.5 + 15 + 0 + 7.5 == 65.0
    assert res["recommendation"] == "CONSIDER"  # 60 <= 65 < 75
    fit = res["fit"]
    assert fit["status"] == "ok" and fit["source"] == "evaluator" and fit["confidence"] == "alta"
    assert fit["parts"] == {"role": 1.0, "strengths": 0.5, "level": 1.0, "learning": 0.0, "sector": 0.5}
    assert fit["dropped"] == []
    assert len(calls) == 1 and calls[0][2]["system"] == evaluator.SYSTEM
    usage = [json.loads(line) for line in (sr.DIR / "uso.jsonl").read_text().splitlines()]
    assert [u["via"] for u in usage] == ["evaluador"] and sr.daily_usage()["calls"] == 1


def test_a_quote_that_is_not_in_the_posting_is_dropped_and_its_criterion_counts_zero(stub_credential_store):
    invented = {**GOOD[0], "quote": "fully remote with equity and a four day week"}
    res = score(sr.Caller(keychain=Store(), api=fake_api([], answer([invented] + GOOD[1:]))))

    fit = res["fit"]
    assert res["final_score"] == 12.5 + 15 + 0 + 7.5 == 35.0 and res["recommendation"] == "SKIP"
    assert [(d["criterion"], d["problem"]) for d in fit["dropped"]] == [("role", "la cita no aparece en la vacante")]
    assert fit["criteria"]["role"]["points"] == 0 and fit["criteria"]["role"]["counted"] is False
    assert "fully remote" not in json.dumps(fit["criteria"]) and "fully remote" not in " ".join(fit_ui.quotes(res))  # an unverified quote is never shown as evidence


def test_a_quote_of_two_words_is_too_short_to_count(stub_credential_store):
    short = {**GOOD[2], "quote": "senior hire"}
    res = score(sr.Caller(keychain=Store(), api=fake_api([], answer(GOOD[:2] + [short] + GOOD[3:]))))

    assert [d["problem"] for d in res["fit"]["dropped"]] == ["cita demasiado corta"]
    assert res["final_score"] == 30 + 12.5 + 0 + 7.5


def test_an_answer_that_grades_too_few_criteria_is_no_reading_and_the_rules_stand_in(stub_credential_store):
    rules = score(None)
    res = score(sr.Caller(keychain=Store(), api=fake_api([], answer(GOOD[:2]))))

    assert res["fit"]["status"] == "no_evidence"
    assert res["final_score"] == rules["final_score"] == res["rules_score"]
    assert fit_ui.source_text(res) == "Puntaje por reglas"


def test_an_answer_whose_quotes_are_all_invented_is_no_reading_not_a_zero(stub_credential_store):
    """Review round 3: docs/app.md lists «no verified quote» as a reason for the rules score; only a quoted no zeroes a role."""
    invented = [{**g, "quote": "a sentence the posting never says"} for g in GOOD[:3]] + GOOD[3:]
    rules = score(None)
    res = score(sr.Caller(keychain=Store(), api=fake_api([], answer(invented))))

    assert res["fit"]["status"] == "no_evidence" and len(res["fit"]["dropped"]) == 3
    assert res["final_score"] == rules["final_score"] > 0
    assert fit_ui.source_text(res) == "Puntaje por reglas"


@pytest.mark.parametrize("bad", [
    "not json",
    answer([{**GOOD[0], "points": 101}] + GOOD[1:]),  # above every maximum
    answer([{**GOOD[0], "points": -1}] + GOOD[1:]),
    answer([{**GOOD[0], "points": "30"}] + GOOD[1:]),
    answer([{**GOOD[0], "criterion": "salary"}] + GOOD[1:]),
    answer(confidence="seguro"),
])
def test_a_malformed_answer_saves_nothing_and_the_rules_stand_in(bad, stub_credential_store):
    caller = sr.Caller(keychain=Store(), api=lambda text, key, **kw: bad if isinstance(bad, str) else json.dumps(bad))

    res = score(caller)

    assert caller.summary()["failed"] == 1 and res["fit"]["status"] == "pending"
    assert res["final_score"] == res["rules_score"] and not (sr.DIR / "evaluacion").exists()


def test_a_disqualifier_met_by_meaning_and_quoted_is_a_skip_at_zero(stub_credential_store):
    met = {"name": "staffing agency", "quote": "analyze data with SQL and Python", "why": "Es una agencia."}
    unknown = {"name": "night shifts", "quote": "answer support tickets on weekends", "why": "No está en la lista."}
    unquoted = {"name": "customer service representative", "quote": "this is a call center job", "why": "Inventada."}

    res = score(sr.Caller(keychain=Store(), api=fake_api([], answer(disqualifiers=[met, unknown, unquoted]))))

    assert res["final_score"] == 0 and res["recommendation"] == "SKIP" and res["fit"]["status"] == "filtered"
    assert [m["name"] for m in res["fit"]["met"]] == ["staffing agency"]  # only a name of the person's own, with its quote
    clear = score(sr.Caller(keychain=Store(), api=fake_api([], answer(disqualifiers=[unknown, unquoted]))),
                  jd=JD + " Apply now.")  # another posting text: the first answer is cached for the first
    assert clear["final_score"] == 65.0


def test_a_quoted_place_or_pay_outside_the_profile_is_compared_on_the_mac_and_leaves_the_role_at_zero(stub_credential_store):
    chicago = JD.replace("Remote US.", "The job is in an office in Chicago, IL.")
    calls = []
    res = score(sr.Caller(keychain=Store(), api=fake_api(calls, answer(place="an office in Chicago, IL"))),
                location="Chicago, IL", jd=chicago)

    assert len(calls) == 1 and res["final_score"] == 0 and res["fit"]["status"] == "filtered"  # Claude read it first
    assert fit_ui.source_text(res).endswith("no pasa tu lugar o tu sueldo")
    low = JD + " The pay is $40,000 to $50,000 a year."
    res = score(sr.Caller(keychain=Store(), api=fake_api([], answer(pay="$40,000 to $50,000 a year"))), jd=low)
    assert res["final_score"] == 0 and res["fit"]["status"] == "filtered"


def test_a_posting_that_lists_several_places_is_not_zeroed_by_the_one_line_claude_quotes(stub_credential_store):
    """Review round 2: the default branch passed a role when any of the profile's places was in the location or the
    posting; Claude's quoted headquarters line must not turn that pass into a zero."""
    several = JD.replace("Remote US.", "Headquarters in Chicago, IL. We also hire remote from Mexico.")
    res = score(sr.Caller(keychain=Store(), api=fake_api([], answer(place="Headquarters in Chicago, IL."))),
                location="Chicago, IL", jd=several)

    assert res["fit"]["status"] == "ok" and res["final_score"] == 65.0
    assert {c["name"]: c["state"] for c in res["fit"]["filters"]}["geography"] == "pass"


def test_a_word_of_the_posting_never_decides_without_a_quote_from_claude(stub_credential_store):
    word = JD + " We are not a staffing agency. Office in Chicago, IL. Pay: $40,000."
    res = score(sr.Caller(keychain=Store(), api=fake_api([], answer(place="", pay=""))), location="Chicago, IL", jd=word)
    unquoted = score(sr.Caller(keychain=Store(), api=fake_api([], answer(place="an office in Berlin", pay="$10,000"))),
                     location="Chicago, IL", jd=word + " ")

    assert res["final_score"] == unquoted["final_score"] == 65.0 and res["fit"]["status"] == "ok"
    assert triage.score_jd(word, company="Fictional Co", title="Program Manager", location="Chicago, IL",
                           profile=profile())["final_score"] == 0  # the keyword rules would have zeroed it


def test_the_request_carries_the_posting_and_the_profile_words_but_never_places_or_pay(stub_credential_store):
    calls = []
    score(sr.Caller(keychain=Store(), api=fake_api(calls)))

    text = calls[0][0]
    head = text.split("TAREA")[0]
    assert "VACANTE" in head and "HACER (lo que quiere hacer; «principal» pesa más)" in head and "- lead programs" in head
    assert "- staffing agency" in head and "- program manager" in head
    for private in ("mexico", "latin america", "spain", "80000", "60000", "140000"):
        assert private not in head.lower().replace("remote us.", "")  # the profile's places and pay stay on the Mac


def test_the_request_carries_the_persons_main_items_and_their_ideal_share_of_new_work(stub_credential_store):
    """Source: the person's «*» marks and ideal share of new work are sent to the model, not ignored."""
    calls = []
    prof = profile(fit={**LISTS, "do": ["*lead programs", "mentor analysts"], "ideal_new": 30})
    score(sr.Caller(keychain=Store(), api=fake_api(calls)), profiles=[("test", prof)])

    head = calls[0][0].split("TAREA")[0]
    assert "- lead programs (principal)" in head and "- mentor analysts\n" in head
    assert "*" not in head and "PUNTO IDEAL DE TRABAJO NUEVO: 30%" in head


def test_a_profile_without_an_ideal_share_sends_the_default_and_a_new_ideal_is_a_new_reading(stub_credential_store):
    calls = []
    score(sr.Caller(keychain=Store(), api=fake_api(calls)))
    assert "PUNTO IDEAL DE TRABAJO NUEVO: 50%" in calls[0][0]

    caller = sr.Caller(keychain=Store(), api=fake_api(calls))
    caller.automatic = True
    score(caller, profiles=[("test", profile(fit={**LISTS, "ideal_new": 20}))])
    assert len(calls) == 2


def test_one_reading_per_role_is_cached_and_a_changed_profile_reads_it_again_on_its_own(stub_credential_store):
    calls = []
    first = score(sr.Caller(keychain=Store(), api=fake_api(calls)))
    again = score(sr.Caller(keychain=Store(), api=fake_api(calls)))
    assert len(calls) == 1 and again["final_score"] == first["final_score"]
    assert score(None)["final_score"] == first["final_score"]  # a page view reads the cache alone

    edited = profile(fit={**LISTS, "learn": ["python", "machine learning"]})
    caller = sr.Caller(keychain=Store(), api=fake_api(calls))
    caller.automatic = True  # the daily search: a changed list is read again without being asked
    score(caller, profiles=[("test", edited)])
    assert len(calls) == 2


def test_a_reading_bought_per_role_is_found_through_the_listing_key(tmp_path, stub_credential_store):
    """The listing key and the per-role key must agree, or Decidir and the daily search would buy the same reading again."""
    profiles = [("zeta", profile()), ("alfa", profile())]
    calls = []
    raw = {"profiles": [
        {"profile": name, "confidence": "alta", "criteria": GOOD, "disqualifiers": [],
         "place": "Remote US", "pay": ""}
        for name, _ in profiles
    ]}
    bought = triage.score_jd_multi(JD, company="Fictional Co", title="Program Manager", location="Remote US",
                                   profiles=profiles, role_key="role-1",
                                   caller=sr.Caller(keychain=Store(), api=fake_api(calls, raw=raw)))
    assert len(calls) == 1 and bought["fit"]["status"] == "ok"

    path = tmp_path / "JD.md"
    path.write_text(JD, encoding="utf-8")
    row = {"key": "role-1", "jd_path": str(path), "company": "Fictional Co", "title": "Program Manager",
           "location": "Remote US"}
    _, res = app_core.score_row(row, profiles, memo={}, evaluation_key=triage.evaluation_key(profiles))

    assert res["fit"]["status"] == "ok" and res["final_score"] == bought["final_score"]


def test_without_a_key_or_budget_the_rules_stand_in_and_the_screen_says_why(stub_credential_store):
    no_key = score(sr.Caller(keychain=Store(key=None), api=fake_api([])))
    assert no_key["fit"]["status"] == "pending" and no_key["final_score"] == no_key["rules_score"]
    assert fit_ui.source_text(no_key, "role-1") == "Puntaje por reglas"

    sr.set_daily_budget(0)
    calls = []
    score(sr.Caller(keychain=Store(), api=fake_api(calls)))
    assert calls == [] and sr.pending_reason("role-1") == "budget"
    assert fit_ui.source_text(score(None), "role-1") == "Puntaje por reglas"


def test_switched_off_nothing_is_asked_and_the_rules_alone_count(stub_credential_store):
    sr.set_enabled(False)
    calls = []
    res = score(sr.Caller(keychain=Store(), api=fake_api(calls)))

    assert calls == [] and res["fit"]["status"] == "off" and res["final_score"] == triage.score_jd(
        JD, company="Fictional Co", title="Program Manager", location="Remote US", profile=profile())["final_score"]
    assert fit_ui.source_text(res) == "Puntaje por reglas"
    screen = fit_ui.breakdown_html(res)
    assert "apagada" in screen and "Sin lectura" not in screen and "Filtros" not in screen


def test_a_person_who_had_only_the_fit_switch_on_keeps_the_evaluation_on():
    sr._save_state(enabled=False, encaje=True)
    assert evaluator.enabled() is True
    sr.set_enabled(False)
    assert evaluator.enabled() is False


def test_the_evaluated_role_shows_its_source_criteria_and_quotes(stub_credential_store):
    res = score(sr.Caller(keychain=Store(), api=fake_api([])))

    assert fit_ui.source_text(res).startswith("Leída por Claude")
    rows = cards_html.criteria_html(res)
    for label, text in (("Rol", "30 de 30"), ("Fortalezas", "12.5 de 25"), ("Nivel", "15 de 15"),
                        ("Aprendizaje", "0 de 15"), ("Sector", "7.5 de 15")):
        assert label in rows and text in rows
    page = fit_ui.evaluation_html(res)
    assert "«lead continuous improvement programs across operations»" in page and "alto" in page
    assert "Rol · alto" in rows and "Fortalezas · medio" in rows  # the case and the deck show each level and quote too
    assert "«analyze data with SQL and Python»" in rows


def test_the_person_can_pick_their_subscription_for_scoring_and_the_catalog_says_who_receives_it():
    assert providers.accepts("claude_plan", "calificacion")
    sr.set_selection("calificacion", "claude_plan", "sonnet")
    assert sr.selection("calificacion") == {"provider": "claude_plan", "model": "sonnet"}
    assert providers.estimate("calificacion", "claude_plan", "sonnet") == 0.0
    assert "Anthropic" in sr.recipient("calificacion")


def test_plan_account_confirmation_and_timeout_have_one_shared_source():
    sr._save_state(copiloto={"account": "synthetic-account-id"})

    assert sr.confirmed_account() == "synthetic-account-id"
    assert sr.PLAN_TIMEOUT == claude_code.TIMEOUT


@pytest.fixture
def plan(tmp_path, monkeypatch):
    path = claude_standin.install(tmp_path)
    log = tmp_path / "launches.jsonl"
    monkeypatch.setattr(claude_code, "executable", lambda: path)
    monkeypatch.setenv("STANDIN_LOG", str(log))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("STANDIN_SCRIPT", json.dumps({"answer": json.dumps(answer())}))
    sr.set_selection("calificacion", "claude_plan", "sonnet")
    return lambda: claude_standin.read_log(log)


def test_through_the_plan_the_same_reading_runs_with_no_key_no_tools_and_no_money(plan, monkeypatch):
    monkeypatch.setattr(claude_code, "QUOTA_BLOCK", "")
    sr._save_state(copiloto={"on": True, "extra_off": True, "account": claude_code.status()["account"]})

    res = score(sr.Caller(keychain=Store(key=None)))

    (launch,) = plan()
    argv = launch["argv"]
    assert argv[argv.index("--allowedTools") + 1] == "" and argv[argv.index("--tools") + 1] == ""
    assert launch["stdin"].startswith("VACANTE") and "staffing agency" in launch["stdin"] and not launch["env_has_key"]
    assert res["final_score"] == 65.0 and res["fit"]["source"] == "evaluator"
    line = json.loads((sr.DIR / "uso.jsonl").read_text().splitlines()[-1])
    assert (line["via"], line["provider"], line["ok"], line["input_tokens"]) == ("evaluador", "claude_plan", True, 0)
    assert sr.daily_usage()["usd"] == 0.0 and not sr.daily_usage()["unpriced"] and fit_ui.source_text(res) .startswith("Leída por Claude (tu suscripción)")


def test_while_hunter_cannot_show_the_plans_limit_nothing_is_launched_and_the_rules_stand_in(plan):
    res = score(sr.Caller(keychain=Store(key=None)))

    assert plan() == [] and res["fit"]["status"] == "pending" and res["final_score"] == res["rules_score"]
    assert sr.pending_reason("role-1") == "plan_blocked" and sr.plan_readings_today() == 0  # never launched: no limit used
    assert fit_ui.source_text(score(None), "role-1") == "Puntaje por reglas"
    assert not sr.daily_usage()["unpriced"]  # the alias model of a plan send never leaves key-paid uses refused
    assert claude_code.QUOTA_BLOCK in cards_html.second_box_html("csrf")


def test_an_unconfirmed_account_sends_nothing_even_when_the_limit_check_is_lifted(plan, monkeypatch):
    monkeypatch.setattr(claude_code, "QUOTA_BLOCK", "")

    res = score(sr.Caller(keychain=Store(key=None)))

    assert plan() == [] and res["fit"]["status"] == "pending"


def test_a_plan_runner_called_without_an_argument_leaves_its_trace_and_the_rules_stand_in(plan, monkeypatch):
    """Bug guard: a code error on the way to the program (here its runner requires an argument ask_plain does not send)
    was logged as «El modelo devolvió una lectura inválida.» with no trace; it is Hunter's own failure, kept in the log."""
    monkeypatch.setattr(claude_code, "QUOTA_BLOCK", "")
    sr._save_state(copiloto={"on": True, "extra_off": True, "account": claude_code.status()["account"]})

    def run(prompt, system, model, url, secret, tool_names, *, budget, **kw):  # an argument no caller sends
        pytest.fail("a runner missing an argument never runs")
    monkeypatch.setattr(claude_code, "run", run)
    caller = sr.Caller(keychain=Store(key=None))

    res = score(caller)

    assert plan() == [] and res["fit"]["status"] == "pending" and res["final_score"] == res["rules_score"]
    line = json.loads((sr.DIR / "uso.jsonl").read_text().splitlines()[-1])
    assert (line["via"], line["provider"], line["ok"], line["error"]["kind"]) == ("evaluador", "claude_plan", False,
                                                                                    "internal")
    log = (Path(pipeline_db.DB).parent / failures.LOG_NAME).read_text(encoding="utf-8")
    assert "[model call evaluador]" in log and "missing 1 required keyword-only argument: 'budget'" in log
    assert caller.unanswered() == "Hunter falló antes de recibir la lectura."


def test_a_plan_answer_the_mac_rejects_stays_an_invalid_reading_with_no_trace(plan, monkeypatch):
    monkeypatch.setattr(claude_code, "QUOTA_BLOCK", "")
    sr._save_state(copiloto={"on": True, "extra_off": True, "account": claude_code.status()["account"]})
    monkeypatch.setenv("STANDIN_SCRIPT", json.dumps({"answer": "no es json"}))

    res = score(sr.Caller(keychain=Store(key=None)))

    assert len(plan()) == 1 and res["fit"]["status"] == "pending" and res["final_score"] == res["rules_score"]
    line = json.loads((sr.DIR / "uso.jsonl").read_text().splitlines()[-1])
    assert line["error"] == {"kind": "invalid_response", "message": "El modelo devolvió una lectura inválida.",
                             "company": "Anthropic (tu plan)"}
    assert not (Path(pipeline_db.DB).parent / failures.LOG_NAME).exists()


def test_the_plans_daily_count_holds_back_readings_without_spending_money(plan, monkeypatch):
    monkeypatch.setattr(claude_code, "QUOTA_BLOCK", "")
    sr._save_state(copiloto={"on": True, "extra_off": True, "account": claude_code.status()["account"]})
    monkeypatch.setattr(sr, "PLAN_DAILY_READINGS", 1)

    score(sr.Caller(keychain=Store(key=None)))
    other = triage.score_jd_multi(JD + " Extra.", company="Fictional Co", title="Program Manager", location="Remote US",
                                  profiles=[("test", profile())], role_key="role-2",
                                  caller=sr.Caller(keychain=Store(key=None)))

    assert len(plan()) == 1 and other["fit"]["status"] == "pending" and sr.pending_reason("role-2") == "plan_cap"
    assert sr.plan_readings_today() == 1


def test_every_send_through_the_plan_counts_against_its_daily_limit_whatever_its_use(tmp_path):
    import datetime as dt
    today = dt.date.today().isoformat()
    sr._log_usage({}, "sonnet", True, via="extraer", provider="claude_plan", budget_day=today)
    sr._log_usage({}, "sonnet", False, {"kind": "plan_blocked"}, via="evaluador", provider="claude_plan", budget_day=today)
    sr._log_usage({}, "sonnet", False, {"kind": "plan"}, via="evaluador_manual", provider="claude_plan", budget_day=today)

    assert sr.plan_readings_today() == 2  # the refused launch never reached the program


# What a model that ignores "only a JSON object" sends: the object wrapped in a sentence, which json.loads refuses.
PROSE = 'Claro, aquí tienes la evaluación en JSON: {"profiles": []}'
WIRE = {"deepseek": {"choices": [{"finish_reason": "stop", "message": {"content": PROSE}}],
                     "usage": {"prompt_tokens": 3120, "completion_tokens": 41}},
        "anthropic": {"content": [{"type": "text", "text": PROSE}], "stop_reason": "end_turn",
                      "usage": {"input_tokens": 3120, "output_tokens": 41}}}


@pytest.mark.parametrize("provider, model, service", [("deepseek", "deepseek-flash", "DeepSeek"),
                                                      ("claude_plan", "sonnet", "Anthropic (tu plan)"),
                                                      ("anthropic", "claude-haiku-5-5", "Claude")])
def test_an_answer_the_mac_rejects_names_the_provider_that_sent_it(provider, model, service, request, monkeypatch):
    """Bug guard: an evaluation or page-extraction answer that failed the Mac's check named Claude whatever provider the
    person chose (Último error, Leer con el modelo and Mandar vacante's message); it names the one that sent it."""
    if provider == "claude_plan":
        launches = request.getfixturevalue("plan")
        monkeypatch.setenv("STANDIN_SCRIPT", json.dumps({"answer": PROSE}))
        monkeypatch.setattr(claude_code, "QUOTA_BLOCK", "")
        sr._save_state(copiloto={"on": True, "extra_off": True, "account": claude_code.status()["account"]})
        caller = sr.Caller(keychain=Store(key=None))
    else:
        sent = []

        def wire(req, timeout):
            sent.append(req.full_url)
            return io.BytesIO(json.dumps(WIRE[provider]).encode())
        sr.set_selection("calificacion", provider, model)
        caller = sr.Caller(keychain=Store(), api=lambda text, key, **kw: providers.call(text, key, wire, **kw))
        launches = lambda: sent  # noqa: E731

    res = score(caller)

    assert len(launches()) == 1 and res["fit"]["status"] == "pending" and res["final_score"] == res["rules_score"]
    told = f"La respuesta de {service} no se pudo usar."
    assert caller.unanswered() == told  # Mandar vacante: «No pude leer la página con el modelo. » + this
    assert (f"{told} Por ahora cuenta el puntaje de reglas. El modelo devolvió una lectura inválida."
            in cards_html.second_box_html("csrf"))  # Último error, and the line Leer con el modelo leaves
    line = json.loads((sr.DIR / "uso.jsonl").read_text().splitlines()[-1])
    assert (line["provider"], line["error"]["kind"], line["error"].get("company")) == (
        provider, "invalid_response", {"deepseek": "DeepSeek", "claude_plan": "Anthropic (tu plan)"}.get(provider))


def test_the_profiles_weights_share_the_points_of_role_strengths_and_learning():
    assert evaluator.maxima(profile()) == evaluator.POINTS  # no weights saved: 30, 25, 15, 15, 15
    weights = profile(fit={**LISTS, "weights": {"role": 5, "strengths": 4, "learning": 3}})
    assert evaluator.maxima(weights) == {"role": 29.2, "strengths": 23.3, "level": 15, "learning": 17.5, "sector": 15}
    assert "PUNTOS MÁXIMOS POR CRITERIO: role 29.2, strengths 23.3, level 15, learning 17.5, sector 15" in \
        evaluator.profile_text("test", weights)


def test_a_criterion_the_person_weighted_to_zero_scores_zero_without_dividing_by_zero():
    """Weights role 0, strengths 50, learning 50 share the 70 points: strengths 35, learning 35, role 0. The model is
    told `role 0`; its 30 role points count nothing, and the total is the strengths, level and sector points (35)."""
    weights = profile(fit={**LISTS, "weights": {"role": 0, "strengths": 50, "learning": 50}})
    entry = evaluator._validate(json.dumps(answer()), {"test"})["test"]
    verified = evaluator.verify(entry, JD, weights)
    scored = evaluator.score(verified)

    assert verified["maxima"] == {"role": 0.0, "strengths": 35.0, "level": 15, "learning": 35.0, "sector": 15}
    assert verified["criteria"]["role"]["level"] == "sin peso" and verified["criteria"]["role"]["points"] == 0.0
    assert scored["score"] == 35.0 and scored["parts"]["role"] == 0.0 and scored["parts"]["strengths"] == round(12.5 / 35, 3)


def test_points_above_the_profiles_maximum_count_at_the_maximum(stub_credential_store):
    weights = profile(fit={**LISTS, "weights": {"role": 5, "strengths": 4, "learning": 3}})
    res = score(sr.Caller(keychain=Store(), api=fake_api([])), profiles=[("test", weights)])

    assert res["fit"]["criteria"]["role"]["points"] == 29.2  # the model gave 30 against a maximum of 29.2
    assert res["fit"]["maxima"]["role"] == 29.2 and "29.2 de 29.2" in cards_html.criteria_html(res)


def test_a_profile_without_lists_is_told_so_on_the_card_and_the_case(stub_credential_store):
    res = score(sr.Caller(keychain=Store(), api=fake_api([])), profiles=[("test", profile(fit={}))])

    assert res["fit"]["no_lists"] is True
    assert "no tiene listas" in cards_html.criteria_html(res) and "no tiene listas" in fit_ui.evaluation_html(res)


def test_a_profile_without_lists_is_graded_against_its_titles_skills_and_sectors(stub_credential_store):
    """The approved plan: «Sin listas, Claude usa los títulos, habilidades y sectores de tu perfil»; skills may sit in groups."""
    calls = []
    bare = profile(fit={}, skills={"groups": {"ops": ["lean", "roadmap"], "data": ["sql", "lean"]}})
    score(sr.Caller(keychain=Store(), api=fake_api(calls)), profiles=[("test", bare)])

    text = calls[0][0]
    assert "HABILIDADES:\n- lean\n- roadmap\n- sql\n" in text and "HACER (lo que quiere hacer; «principal» pesa más):\n- (vacío)" in text
    assert "Si HACER está vacío, usa los PUESTOS QUE BUSCA: compara el trabajo del día a día" in text and "Si FORTALEZAS está vacío, usa sus HABILIDADES" in text


def test_the_form_default_weights_give_the_plans_maxima_so_saving_untouched_changes_nothing():
    """Review round 3: «Pesos por omisión: rol 30, fortalezas 25, nivel 15, aprendizaje 15, sector 15» (the approved plan)."""
    from tooling import role_fit
    saved_untouched = {"fit": {"weights": role_fit.prefs({})["weights"]}}

    assert evaluator.maxima({}) == evaluator.maxima(saved_untouched) == {
        "role": 30, "strengths": 25, "level": 15, "learning": 15, "sector": 15}
    page = fit_ui.form_html(saved_untouched, {}, lambda n, label: "", lambda n, label: "")
    assert "el máximo de Rol es 30, el de Fortalezas 25 y el de Aprendizaje 15" in page
    old = {"fit": {"weights": {"role": 5, "strengths": 4, "learning": 3}}}
    assert "el máximo de Rol es 29.2, el de Fortalezas 23.3 y el de Aprendizaje 17.5" in fit_ui.form_html(
        old, {}, lambda n, label: "", lambda n, label: "")
