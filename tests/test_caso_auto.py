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
import sqlite3
import threading
from types import SimpleNamespace

import pytest

from tests import eval_caso as ev
from tooling import app as app_mod, report
from tooling import (app_core, caso, caso_auto, cv_gen, decision, drafting, interview_coach as coach, outreach,
                     pipeline_db, providers, second_reader as sr, triage)

SECRET = "synthetic-test-credential"
DAY = ev.TODAY
NEXT_DAY = "2026-12-22"


@pytest.fixture
def world(monkeypatch):
    keys = ev.build_world()
    monkeypatch.setattr(triage, "load_profiles", lambda path=None: [])
    return keys


@pytest.fixture
def scores(monkeypatch):
    """The verdict and score of each role, by key; a role not named is an APPLY at 95. The result carries what the
    harness reads of a scored role (profile, lane, variant), as the recording was made with."""
    table = {}

    def fake(row, profiles, caller=None, **memo):
        verdict, score = table.get(row["key"], ("APPLY", 95))
        return "", {**ev.world()["result"], "recommendation": verdict, "final_score": score, "deltas": []}
    monkeypatch.setattr(app_core, "score_row", fake)
    return table


def set_status(key, status):
    con = sqlite3.connect(pipeline_db.DB)
    try:
        con.execute("UPDATE opportunities SET status=? WHERE key=?", (status, key))
        con.commit()
    finally:
        con.close()


def undecided(keys, *ids):
    for rid in ids:
        set_status(keys[rid], None)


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


def test_antes_prepares_undecided_apply_roles_best_first_up_to_the_cap(world, scores):
    undecided(world, "tailspin", "wingtip", "lucerne")
    scores.update({world["tailspin"]: ("APPLY", 90), world["lucerne"]: ("APPLY", 85), world["wingtip"]: ("APPLY", 80)})
    caso_auto.activate("antes", 2, DAY)
    app, events = runner()
    ran = app.caso_auto.run_antes(DAY)
    assert ran == [world["tailspin"], world["lucerne"]]
    assert has_case(world["tailspin"]) and has_case(world["lucerne"])
    assert not has_case(world["wingtip"]) and caso.runs(world["wingtip"]) == []
    assert [e for e in events if e[0] == "role"] == []  # the trigger never goes through a batch's own events
    assert sum(e[0] == "key" for e in events) == 1  # one key read for the whole batch
    assert {run["trigger"] for key in ran for run in caso.runs(key)} == {"antes"}
    # The cap is a day's: a second search the same day prepares nothing, the next day takes the next role.
    assert app.caso_auto.run_antes(DAY) == []
    assert app.caso_auto.run_antes(NEXT_DAY) == [world["wingtip"]]


def test_antes_leaves_decided_sent_and_closed_roles_alone(world, scores):
    set_status(world["tailspin"], "To Apply")
    set_status(world["wingtip"], "Applied")
    set_status(world["lucerne"], "Withdrawn")
    scores.update({world["tailspin"]: ("APPLY", 99), world["wingtip"]: ("APPLY", 98), world["lucerne"]: ("APPLY", 97)})
    caso_auto.activate("antes", 5, DAY)
    app, events = runner()
    assert app.caso_auto.run_antes(DAY) == []
    assert events == [] and all(caso.runs(key) == [] for key in world.values())


def test_antes_leaves_roles_below_the_threshold_even_with_a_confirmed_referral(world, scores):
    undecided(world, "lucerne")
    scores[world["lucerne"]] = ("CONSIDER", 70)
    caso_auto.activate("antes", 5, DAY)
    app, _ = runner()
    assert app.caso_auto.run_antes(DAY) == []
    # A confirmed referral lets Postular accept a CONSIDER role; it does not make the trigger prepare it.
    outreach.confirm(world["lucerne"], "referral", "", "", action="sent", today=DAY)
    outreach.confirm(world["lucerne"], "referral", "", "", action="confirmed", today=DAY)
    assert app.caso_auto.run_antes(DAY) == []
    assert all(caso.runs(key) == [] for key in world.values())


def test_a_role_decided_after_the_list_was_read_is_left_alone(world, scores):
    undecided(world, "tailspin")
    caso_auto.activate("antes", 5, DAY)
    app, events = runner()
    set_status(world["tailspin"], "To Apply")  # the person decided while the batch waited
    keys = caso.Keys(ev.Store(events, SECRET))
    assert app.caso_auto._prepare(world["tailspin"], "antes", keys, DAY, []) == "decided"
    assert events == [] and caso.runs(world["tailspin"]) == []


def test_a_provider_that_refuses_and_spends_nothing_stops_the_batch_and_burns_no_role(world, scores):
    undecided(world, "tailspin", "wingtip", "lucerne")
    caso_auto.activate("antes", 5, DAY)
    events = []
    app = SimpleNamespace(lock=threading.RLock(), targets_path=None)

    def refused(text, key, **kw):
        raise coach.APIError("http", "Insufficient Balance", status=402)
    app.caso_auto = caso_auto.Runner(app, api=refused, keychain=ev.Store(events, SECRET))
    assert app.caso_auto.run_antes(DAY) == []
    assert sum(len(caso.runs(key)) for key in world.values()) == 1  # the first role met it; the others never tried
    assert caso_auto.done_today(DAY) == []
    wire = ev.Wire(events, ev.load_replies())
    app.caso_auto.api = lambda text, k, **kw: providers.call(text, k, wire, **kw)
    assert len(app.caso_auto.run_antes(NEXT_DAY)) == 3  # the account works again: nothing was burnt


def test_only_a_run_that_reached_the_model_keeps_a_role_from_being_tried_again(world, scores):
    key = world["lucerne"]
    row = ev.row(key)

    def keep(step):
        caso.record(row, {"id": "0123456789ab", "trigger": "antes", "steps": [step]}, threading.RLock())
        return caso_auto.tried(key)
    assert keep({"step": "cv", "outcome": "error", "tokens": {"input": 0, "output": 0}, "receipt": "x"}) is False
    assert keep({"step": "cv", "outcome": "gate", "tokens": {"input": 900, "output": 200}}) is True


def test_an_exhausted_budget_stops_the_batch_before_any_key_is_read(world, scores):
    undecided(world, "tailspin", "wingtip", "lucerne")
    sr.set_daily_budget(0.05)  # under any role's worst case
    caso_auto.activate("antes", 5, DAY)
    app, events = runner()
    assert app.caso_auto.run_antes(DAY) == []
    assert not any(e[0] in ("key", "send") for e in events)
    # Equal scores go by company: Lucerne is first, says why, and the others were not tried.
    assert len(caso.runs(world["lucerne"])) == 1
    assert caso.runs(world["tailspin"]) == [] and caso.runs(world["wingtip"]) == [] and caso_auto.done_today(DAY) == []  # a refused role does not use the cap
    # The refusal sent nothing, so the role is not burnt: once the budget holds it, the next search prepares it.
    sr.set_daily_budget(5.0)
    assert app.caso_auto.run_antes(NEXT_DAY) == [world["lucerne"], world["tailspin"], world["wingtip"]]


def test_a_missing_key_stops_the_batch_and_leaves_every_role_for_the_next_search(world, scores):
    undecided(world, "tailspin", "wingtip", "lucerne")
    caso_auto.activate("antes", 5, DAY)
    events = []
    app = SimpleNamespace(lock=threading.RLock(), targets_path=None)
    app.caso_auto = caso_auto.Runner(app, api=lambda *a, **kw: pytest.fail("nothing may be sent"),
                                     keychain=ev.Store(events, ""))
    assert app.caso_auto.run_antes(DAY) == []
    assert sum(e[0] == "key" for e in events) == 1  # the first role met it; the others never asked
    assert sum(len(caso.runs(key)) for key in world.values()) == 1
    assert caso_auto.done_today(DAY) == []
    app.caso_auto.keychain = ev.Store(events, SECRET)
    app.caso_auto.api = lambda text, k, **kw: providers.call(text, k, ev.Wire(events, ev.load_replies()), **kw)
    assert len(app.caso_auto.run_antes(DAY)) == 3


def test_nothing_runs_without_an_activation_that_still_matches_the_chosen_models(world, scores, monkeypatch):
    undecided(world, "tailspin")
    app, events = runner()
    assert app.caso_auto.after_search() is False and app.caso_auto.run_antes(DAY) == []
    caso_auto.activate("antes", 5, DAY)
    assert caso_auto.active()["tope"] == 5
    sr.set_selection("cv", "anthropic", "claude-sonnet-5-5")  # another model for one step voids the activation
    assert caso_auto.active() is None and caso_auto.config() is not None
    assert app.caso_auto.after_search() is False and app.caso_auto.run_antes(DAY) == []
    assert events == [] and caso.runs(world["tailspin"]) == []


def test_the_search_hands_the_worker_its_job_once_activated(world, scores, monkeypatch, tmp_path):
    """The app's own Search, with its sources stubbed, ends by starting the worker."""
    undecided(world, "tailspin")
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
    assert "Error" not in [label for label, _, _ in search.status["lines"]] and has_case(world["tailspin"])


def test_a_daily_search_finished_by_the_06_30_process_starts_the_worker_once(world, scores, tmp_path):
    """scheduled_daily.py runs in its own process and leaves data/reports/<day>.html; the app picks that up."""
    reports = pathlib.Path(report.REPORTS_DIR)
    reports.mkdir(parents=True, exist_ok=True)
    (reports / "2026-12-20.html").write_text("<html></html>")  # an old search, before the person's activation
    undecided(world, "tailspin")
    caso_auto.activate("antes", 5, DAY)
    app, _ = runner()
    assert app.caso_auto.after_scheduled() is False and not has_case(world["tailspin"])
    (reports / "2026-12-21.html").write_text("<html></html>")  # tonight's search
    assert app.caso_auto.after_scheduled() is True
    app.caso_auto.wait()
    assert has_case(world["tailspin"])
    assert app.caso_auto.after_scheduled() is False  # the same report is handled once


def postular(app, key, **extra):
    form = {"d": "aplicar", "k": key, **extra}
    return decision.decide(app, [], form)


def test_al_postular_prepares_the_role_right_after_the_decision(world, scores):
    undecided(world, "tailspin", "lucerne")
    caso_auto.activate("al_postular", 5, DAY)
    app, events = runner()
    assert app.caso_auto.run_antes(DAY) == []  # this mode never prepares anything before the person decides
    ok, _, row, _ = postular(app, world["lucerne"])
    assert ok and row["key"] == world["lucerne"]
    app.caso_auto.wait()
    assert has_case(world["lucerne"]) and not has_case(world["tailspin"])
    assert [run["trigger"] for run in caso.runs(world["lucerne"])] == ["al_postular"]
    assert ev.row(world["lucerne"])["status"] == "To Apply"
    assert all(not d["approved"] for d in drafting.drafts(ev.row(world["lucerne"]), "application"))  # still drafts


def test_al_postular_also_prepares_a_confirmed_referral_postular(world, scores):
    undecided(world, "lucerne")
    scores[world["lucerne"]] = ("CONSIDER", 70)
    caso_auto.activate("al_postular", 5, DAY)
    app, _ = runner()
    ok, text, _, _ = postular(app, world["lucerne"])
    assert not ok and "referencia" in text.lower()  # the gate's rule for CONSIDER stands
    app.caso_auto.wait()
    assert not has_case(world["lucerne"])
    outreach.confirm(world["lucerne"], "referral", "", "", action="sent", today=DAY)
    outreach.confirm(world["lucerne"], "referral", "", "", action="confirmed", today=DAY)
    ok, _, _, _ = postular(app, world["lucerne"], motivo="Conozco a quien lleva el equipo")
    assert ok
    app.caso_auto.wait()
    assert has_case(world["lucerne"])


def test_the_other_mode_and_a_refused_postular_run_nothing(world, scores):
    undecided(world, "tailspin", "lucerne")
    scores[world["lucerne"]] = ("SKIP", 20)
    caso_auto.activate("al_postular", 5, DAY)
    app, events = runner()
    ok, _, _, _ = postular(app, world["lucerne"])  # SKIP without the person's «de todos modos»: refused
    assert not ok
    caso_auto.activate("antes", 5, DAY)
    ok, _, _, _ = postular(app, world["tailspin"])  # «antes» prepares on a search, never on Postular
    assert ok
    app.caso_auto.wait()
    assert events == [] and all(caso.runs(key) == [] for key in world.values())


def test_a_batch_that_planned_a_role_before_the_worker_prepared_it_pays_nothing_twice(world, scores):
    """«Al postular» starts the worker on Postular while Por enviar's batch is still holding its own plan."""
    undecided(world, "lucerne")
    caso_auto.activate("al_postular", 5, DAY)
    app, events = runner()
    row = ev.row(world["lucerne"])
    planned = caso.plan(row, ev.world()["result"])
    assert postular(app, world["lucerne"])[0]
    app.caso_auto.wait()
    spent = len(events)
    keys = caso.Keys(ev.Store(events, SECRET))
    wire = ev.Wire(events, ev.load_replies())
    late = caso.run(ev.row(world["lucerne"]), ev.world()["result"], planned, DAY, keys=keys, lock=app.lock,
                    api=lambda text, k, **kw: providers.call(text, k, wire, **kw))
    assert len(events) == spent and [s["step"] for s in late["steps"] if s["step"] in caso.STEPS] == []
    assert len(drafting.drafts(ev.row(world["lucerne"]), "application")) == 1


def test_a_step_another_run_is_preparing_is_left_to_it(world, scores):
    undecided(world, "lucerne")
    app, events = runner()
    row = ev.row(world["lucerne"])
    planned = caso.plan(row, ev.world()["result"])
    caso._flight.add((world["lucerne"], "cv"))
    try:
        run = caso.run(row, ev.world()["result"], planned, DAY, keys=caso.Keys(ev.Store(events, SECRET)), lock=app.lock,
                       api=lambda text, k, **kw: providers.call(text, k, ev.Wire(events, ev.load_replies()), **kw))
    finally:
        caso._flight.discard((world["lucerne"], "cv"))
    assert [s["step"] for s in run["steps"] if s["step"] in caso.STEPS] == ["nota"]
    assert caso._flight == set()
