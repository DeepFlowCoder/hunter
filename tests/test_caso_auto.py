"""When Hunter prepares a case on its own (tooling/caso_auto.py), on the invented search of tests/fixtures/caso/.

Intent: the case-before-deciding goal. After each search, roles that are not decided and score at or above their
winning profile's apply threshold (verdict APPLY) are prepared in the background, best score first, up to the
person's daily cap (default 5), never one decided, sent or closed, never one below the threshold; with «al postular»
the harness runs right after Postular (a confirmed-referral Postular included); nothing runs until the one-time
activation, and an exhausted budget stops the batch before any key is read. Every run is tooling/caso.py's harness
replaying the recorded real replies of tests/fixtures/caso/replies/, so no network is touched. Expected values are
typed from the fixtures' scores and the goal's rules.
"""
import pathlib
import threading
from types import SimpleNamespace

import pytest

from tests import eval_caso as ev
from tooling import app as app_mod, report
from tooling import (caso, caso_auto, cv_gen, decision, drafting, interview_coach as coach, outreach,
                     providers, second_reader as sr, triage)
from tests.support_caso_auto import DAY, SECRET, set_status, undecided

NEXT_DAY = "2026-12-22"


def runner(events=None):
    events = [] if events is None else events
    wire = ev.Wire(events, ev.load_replies())
    app = SimpleNamespace(lock=threading.RLock(), targets_path=None)
    app.caso_auto = caso_auto.Runner(app, api=lambda text, k, **kw: providers.call(text, k, wire, **kw),
                                     keychain=ev.Store(events, SECRET))
    return app, events


def has_case(key):
    row = ev.row(key)
    return bool(cv_gen.drafts(row)) and bool(drafting.drafts(row, "application"))


def test_antes_prepares_undecided_apply_roles_best_first_up_to_the_cap(caso_world, scores):
    undecided(caso_world, "tailspin", "wingtip", "lucerne")
    scores.update({caso_world["tailspin"]: ("APPLY", 90), caso_world["lucerne"]: ("APPLY", 85), caso_world["wingtip"]: ("APPLY", 80)})
    caso_auto.activate("antes", 2, DAY)
    app, events = runner()
    ran = app.caso_auto.run_antes(DAY)
    assert ran == [caso_world["tailspin"], caso_world["lucerne"]]
    assert has_case(caso_world["tailspin"]) and has_case(caso_world["lucerne"])
    assert not has_case(caso_world["wingtip"]) and caso.runs(caso_world["wingtip"]) == []
    assert [e for e in events if e[0] == "role"] == []  # the trigger never goes through a batch's own events
    assert sum(e[0] == "key" for e in events) == 1  # one key read for the whole batch
    assert {run["trigger"] for key in ran for run in caso.runs(key)} == {"antes"}
    # The cap is a day's: a second search the same day prepares nothing, the next day takes the next role.
    assert app.caso_auto.run_antes(DAY) == []
    assert app.caso_auto.run_antes(NEXT_DAY) == [caso_world["wingtip"]]


def test_antes_leaves_decided_sent_and_closed_roles_alone(caso_world, scores):
    set_status(caso_world["tailspin"], "To Apply")
    set_status(caso_world["wingtip"], "Applied")
    set_status(caso_world["lucerne"], "Withdrawn")
    scores.update({caso_world["tailspin"]: ("APPLY", 99), caso_world["wingtip"]: ("APPLY", 98), caso_world["lucerne"]: ("APPLY", 97)})
    caso_auto.activate("antes", 5, DAY)
    app, events = runner()
    assert app.caso_auto.run_antes(DAY) == []
    assert events == [] and all(caso.runs(key) == [] for key in caso_world.values())


def test_antes_leaves_roles_below_the_threshold_even_with_a_confirmed_referral(caso_world, scores):
    undecided(caso_world, "lucerne")
    scores[caso_world["lucerne"]] = ("CONSIDER", 70)
    caso_auto.activate("antes", 5, DAY)
    app, _ = runner()
    assert app.caso_auto.run_antes(DAY) == []
    # A confirmed referral lets Postular accept a CONSIDER role; it does not make the trigger prepare it.
    outreach.confirm(caso_world["lucerne"], "referral", "", "", action="sent", today=DAY)
    outreach.confirm(caso_world["lucerne"], "referral", "", "", action="confirmed", today=DAY)
    assert app.caso_auto.run_antes(DAY) == []
    assert all(caso.runs(key) == [] for key in caso_world.values())


def test_a_role_decided_after_the_list_was_read_is_left_alone(caso_world, scores):
    undecided(caso_world, "tailspin")
    caso_auto.activate("antes", 5, DAY)
    app, events = runner()
    set_status(caso_world["tailspin"], "To Apply")  # the person decided while the batch waited
    keys = caso.Keys(ev.Store(events, SECRET))
    assert app.caso_auto._prepare(caso_world["tailspin"], "antes", keys, DAY, []) == "decided"
    assert events == [] and caso.runs(caso_world["tailspin"]) == []


def test_a_provider_that_refuses_and_spends_nothing_stops_the_batch_and_burns_no_role(caso_world, scores):
    undecided(caso_world, "tailspin", "wingtip", "lucerne")
    caso_auto.activate("antes", 5, DAY)
    events = []
    app = SimpleNamespace(lock=threading.RLock(), targets_path=None)

    def refused(text, key, **kw):
        raise coach.APIError("http", "Insufficient Balance", status=402)
    app.caso_auto = caso_auto.Runner(app, api=refused, keychain=ev.Store(events, SECRET))
    assert app.caso_auto.run_antes(DAY) == []
    assert sum(len(caso.runs(key)) for key in caso_world.values()) == 1  # the first role met it; the others never tried
    assert caso_auto.done_today(DAY) == []
    wire = ev.Wire(events, ev.load_replies())
    app.caso_auto.api = lambda text, k, **kw: providers.call(text, k, wire, **kw)
    assert len(app.caso_auto.run_antes(NEXT_DAY)) == 3  # the account works again: nothing was burnt


def test_only_a_run_that_reached_the_model_keeps_a_role_from_being_tried_again(caso_world, scores):
    key = caso_world["lucerne"]
    row = ev.row(key)

    def keep(step):
        caso.record(row, {"id": "0123456789ab", "trigger": "antes", "steps": [step]}, threading.RLock())
        return caso_auto.tried(key)
    assert keep({"step": "cv", "outcome": "error", "tokens": {"input": 0, "output": 0}, "receipt": "x"}) is False
    assert keep({"step": "cv", "outcome": "gate", "tokens": {"input": 900, "output": 200}}) is True


def test_an_exhausted_budget_stops_the_batch_before_any_key_is_read(caso_world, scores):
    undecided(caso_world, "tailspin", "wingtip", "lucerne")
    sr.set_daily_budget(0.05)  # under any role's worst case
    caso_auto.activate("antes", 5, DAY)
    app, events = runner()
    assert app.caso_auto.run_antes(DAY) == []
    assert not any(e[0] in ("key", "send") for e in events)
    # Equal scores go by company: Lucerne is first, says why, and the others were not tried.
    assert len(caso.runs(caso_world["lucerne"])) == 1
    assert caso.runs(caso_world["tailspin"]) == [] and caso.runs(caso_world["wingtip"]) == [] and caso_auto.done_today(DAY) == []  # a refused role does not use the cap
    # The refusal sent nothing, so the role is not burnt: once the budget holds it, the next search prepares it.
    sr.set_daily_budget(5.0)
    assert app.caso_auto.run_antes(NEXT_DAY) == [caso_world["lucerne"], caso_world["tailspin"], caso_world["wingtip"]]


def test_a_missing_key_stops_the_batch_and_leaves_every_role_for_the_next_search(caso_world, scores):
    undecided(caso_world, "tailspin", "wingtip", "lucerne")
    caso_auto.activate("antes", 5, DAY)
    events = []
    app = SimpleNamespace(lock=threading.RLock(), targets_path=None)
    app.caso_auto = caso_auto.Runner(app, api=lambda *a, **kw: pytest.fail("nothing may be sent"),
                                     keychain=ev.Store(events, ""))
    assert app.caso_auto.run_antes(DAY) == []
    assert sum(e[0] == "key" for e in events) == 1  # the first role met it; the others never asked
    assert sum(len(caso.runs(key)) for key in caso_world.values()) == 1
    assert caso_auto.done_today(DAY) == []
    app.caso_auto.keychain = ev.Store(events, SECRET)
    app.caso_auto.api = lambda text, k, **kw: providers.call(text, k, ev.Wire(events, ev.load_replies()), **kw)
    assert len(app.caso_auto.run_antes(DAY)) == 3


def test_nothing_runs_without_an_activation_that_still_matches_the_chosen_models(caso_world, scores, monkeypatch):
    undecided(caso_world, "tailspin")
    app, events = runner()
    assert app.caso_auto.after_search() is False and app.caso_auto.run_antes(DAY) == []
    caso_auto.activate("antes", 5, DAY)
    assert caso_auto.active()["tope"] == 5
    sr.set_selection("cv", "anthropic", "claude-sonnet-5-5")  # another model for one step voids the activation
    assert caso_auto.active() is None and caso_auto.config() is not None
    assert app.caso_auto.after_search() is False and app.caso_auto.run_antes(DAY) == []
    assert events == [] and caso.runs(caso_world["tailspin"]) == []


def test_a_model_chosen_while_a_role_is_prepared_stops_the_steps_still_to_come(caso_world, scores):
    # Intent: the security review's finding that the automatic run checked the activation once per role, so a model
    # chosen in Ajustes mid-run still got the next step sent with a key read under the activation.
    undecided(caso_world, "tailspin")
    caso_auto.activate("antes", 5, DAY)
    events = []
    wire = ev.Wire(events, ev.load_replies())

    def send(text, k, **kw):  # the person picks another note model while the CV is being written
        answer = providers.call(text, k, wire, **kw)
        sr.set_selection("borradores", "anthropic", "claude-opus-5-5")
        return answer
    app = SimpleNamespace(lock=threading.RLock(), targets_path=None)
    app.caso_auto = caso_auto.Runner(app, api=send, keychain=ev.Store(events, SECRET))
    app.caso_auto.run_antes(DAY)
    assert [step for _, _, step in (e for e in events if e[0] == "send")] == ["cv"]
    steps = {s["step"]: s for s in caso.runs(caso_world["tailspin"])[-1]["steps"]}
    assert steps["cv"]["outcome"] == "saved"
    assert steps["nota"]["outcome"] == "refused" and steps["nota"]["error"] == caso.OFF
    assert drafting.drafts(ev.row(caso_world["tailspin"]), "application") == []


def test_the_search_hands_the_worker_its_job_once_activated(caso_world, scores, monkeypatch, tmp_path):
    """The app's own Search, with its sources stubbed, ends by starting the worker."""
    undecided(caso_world, "tailspin")
    caso_auto.activate("antes", 5, DAY)
    app, _ = runner()
    app.gmail_state, app.inbox_dir, app.targets_path = None, None, str(tmp_path / "no-targets.yaml")
    monkeypatch.setattr(app_mod.gmail_alerts, "load_state", lambda path: {})
    monkeypatch.setattr(app_mod.linkedin_alerts, "read_inputs", lambda inbox=None: [])
    monkeypatch.setattr(triage, "run_daily", lambda *a, **kw: {
        "scored": [], "needs_jd": [], "second_reader": {"calls": 0, "failed": 0}})
    search = app_mod.Search(app)
    assert search.start() is True
    search.thread.join()
    app.caso_auto.wait()
    assert "Error" not in [label for label, _, _ in search.status["lines"]] and has_case(caso_world["tailspin"])


def test_a_daily_search_finished_by_the_06_30_process_starts_the_worker_once(caso_world, scores, tmp_path):
    """scheduled_daily.py runs in its own process and leaves data/reports/<day>.html; the app picks that up."""
    reports = pathlib.Path(report.REPORTS_DIR)
    reports.mkdir(parents=True, exist_ok=True)
    (reports / "2026-12-20.html").write_text("<html></html>")  # an old search, before the person's activation
    undecided(caso_world, "tailspin")
    caso_auto.activate("antes", 5, DAY)
    app, _ = runner()
    assert app.caso_auto.after_scheduled() is False and not has_case(caso_world["tailspin"])
    (reports / "2026-12-21.html").write_text("<html></html>")  # tonight's search
    assert app.caso_auto.after_scheduled() is True
    app.caso_auto.wait()
    assert has_case(caso_world["tailspin"])
    assert app.caso_auto.after_scheduled() is False  # the same report is handled once


def postular(app, key, **extra):
    form = {"d": "aplicar", "k": key, **extra}
    return decision.decide(app, [], form)


def test_al_postular_prepares_the_role_right_after_the_decision(caso_world, scores):
    undecided(caso_world, "tailspin", "lucerne")
    caso_auto.activate("al_postular", 5, DAY)
    app, events = runner()
    assert app.caso_auto.run_antes(DAY) == []  # this mode never prepares anything before the person decides
    ok, _, row, _ = postular(app, caso_world["lucerne"])
    assert ok and row["key"] == caso_world["lucerne"]
    app.caso_auto.wait()
    assert has_case(caso_world["lucerne"]) and not has_case(caso_world["tailspin"])
    assert [run["trigger"] for run in caso.runs(caso_world["lucerne"])] == ["al_postular"]
    assert ev.row(caso_world["lucerne"])["status"] == "To Apply"
    assert all(not d["approved"] for d in drafting.drafts(ev.row(caso_world["lucerne"]), "application"))  # still drafts


def test_al_postular_also_prepares_a_confirmed_referral_postular(caso_world, scores):
    undecided(caso_world, "lucerne")
    scores[caso_world["lucerne"]] = ("CONSIDER", 70)
    caso_auto.activate("al_postular", 5, DAY)
    app, _ = runner()
    ok, text, _, _ = postular(app, caso_world["lucerne"])
    assert not ok and "referencia" in text.lower()  # the gate's rule for CONSIDER stands
    app.caso_auto.wait()
    assert not has_case(caso_world["lucerne"])
    outreach.confirm(caso_world["lucerne"], "referral", "", "", action="sent", today=DAY)
    outreach.confirm(caso_world["lucerne"], "referral", "", "", action="confirmed", today=DAY)
    ok, _, _, _ = postular(app, caso_world["lucerne"], motivo="Conozco a quien lleva el equipo")
    assert ok
    app.caso_auto.wait()
    assert has_case(caso_world["lucerne"])


def test_the_other_mode_and_a_refused_postular_run_nothing(caso_world, scores):
    undecided(caso_world, "tailspin", "lucerne")
    scores[caso_world["lucerne"]] = ("SKIP", 20)
    caso_auto.activate("al_postular", 5, DAY)
    app, events = runner()
    ok, _, _, _ = postular(app, caso_world["lucerne"])  # SKIP without the person's «de todos modos»: refused
    assert not ok
    caso_auto.activate("antes", 5, DAY)
    ok, _, _, _ = postular(app, caso_world["tailspin"])  # «antes» prepares on a search, never on Postular
    assert ok
    app.caso_auto.wait()
    assert events == [] and all(caso.runs(key) == [] for key in caso_world.values())


def test_a_batch_that_planned_a_role_before_the_worker_prepared_it_pays_nothing_twice(caso_world, scores):
    """«Al postular» starts the worker on Postular while Por enviar's batch is still holding its own plan."""
    undecided(caso_world, "lucerne")
    caso_auto.activate("al_postular", 5, DAY)
    app, events = runner()
    row = ev.row(caso_world["lucerne"])
    planned = caso.plan(row, ev.world()["result"])
    assert postular(app, caso_world["lucerne"])[0]
    app.caso_auto.wait()
    spent = len(events)
    keys = caso.Keys(ev.Store(events, SECRET))
    wire = ev.Wire(events, ev.load_replies())
    late = caso.run(ev.row(caso_world["lucerne"]), ev.world()["result"], planned, DAY, keys=keys, lock=app.lock,
                    api=lambda text, k, **kw: providers.call(text, k, wire, **kw))
    assert len(events) == spent and [s["step"] for s in late["steps"] if s["step"] in caso.STEPS] == []
    assert len(drafting.drafts(ev.row(caso_world["lucerne"]), "application")) == 1


def test_a_step_another_run_is_preparing_is_left_to_it(caso_world, scores):
    undecided(caso_world, "lucerne")
    app, events = runner()
    row = ev.row(caso_world["lucerne"])
    planned = caso.plan(row, ev.world()["result"])
    caso._flight.add((caso_world["lucerne"], "cv"))
    try:
        run = caso.run(row, ev.world()["result"], planned, DAY, keys=caso.Keys(ev.Store(events, SECRET)), lock=app.lock,
                       api=lambda text, k, **kw: providers.call(text, k, ev.Wire(events, ev.load_replies()), **kw))
    finally:
        caso._flight.discard((caso_world["lucerne"], "cv"))
    assert [s["step"] for s in run["steps"] if s["step"] in caso.STEPS] == ["nota"]
    assert caso._flight == set()
