"""«Comparar modelos» (tooling/cv_compare.py, cv_compare_ui.py): three configurations written for the same roles and
judged blind, and the rule that turns the count into a proposal.

Intent: the measurement goal: the person's choice changes only when a challenger wins; the maximum is held before any
key is read and outside the daily budget; packages are written through the production path, kept private and shown
unnamed; the chosen package becomes the role's draft; a count of 6 of 9 for B, or 6 of 9 for A or 1 or fewer for
today's choice, proposes a change and a button saves it with its effort; `python3 -m tooling.cv_compare` only prints.
The replayed answers of tests/fixtures/caso/replies/ stand in for every configuration, so the tests are about what
Hunter does around them.
"""
import json
import threading

import pytest

from tests import eval_caso as ev
from tooling import caso, cv_compare as cc, cv_gen, documents, drafting, providers, second_reader as sr

SECRET = "synthetic-test-credential"


@pytest.fixture
def world():
    return ev.build_world()


def replay(events):
    return ev.Wire(events, ev.load_replies())


def compared(world):
    return ev.compare(world, replay, SECRET)


def counts(base=0, a=0, b=0, none=0, total=9, judged=None):
    return {"base": base, "A": a, "B": b, "none": none, "total": total,
            "judged": base + a + b + none if judged is None else judged}


# ---------- the configurations and the roles ----------
def test_the_configurations_are_todays_choice_its_successors_and_fable_with_effort_high():
    cfgs = cc.configs()
    assert {use: (c["model"], c["effort"]) for use, c in cfgs["base"].items()} == {
        "cv": ("claude-opus-5-5", None), "borradores": (sr.default_model("borradores"), None)}
    assert cfgs["A"]["cv"] == {"provider": "anthropic", "model": "claude-opus-5-6", "effort": "high"}
    assert cfgs["A"]["borradores"]["model"] == (providers.successor(cfgs["base"]["borradores"]["model"]) or
                                                cfgs["base"]["borradores"]["model"])
    assert all(c == {"provider": "anthropic", "model": "claude-fable-5-2", "effort": "high"} for c in cfgs["B"].values())


def test_the_plan_takes_the_nine_best_with_three_per_profile_at_most():
    items = [{"key": f"{p}{n}", "profile": p, "score": 90 - n - (3 if p == "b" else 0)} for p in "abc" for n in range(5)]
    chosen = cc.choose(items)
    assert len(chosen) == 9
    assert all(sum(x["profile"] == p for x in chosen) == 3 for p in "abc")
    assert [x["score"] for x in chosen] == sorted((x["score"] for x in chosen), reverse=True)


@pytest.mark.parametrize("seen,expected", [
    (counts(b=6, base=3), "B"), (counts(b=5, a=2, base=2), None), (counts(a=6, base=3), "A"),
    (counts(base=1, a=2, b=2, none=4), "A"), (counts(base=2, a=3, b=2, none=2), None),
    (counts(b=9), "B"), (counts(b=6, judged=8), None)])
def test_the_count_proposes_b_then_a_or_nothing(seen, expected):
    assert cc.recommend(seen) == expected


# ---------- writing ----------
def test_three_configurations_are_written_with_their_effort_after_the_maximum_is_held_and_nothing_is_saved(world):
    daily = sr.daily_usage()["usd"]
    report = compared(world)

    assert {name: (col["saved"], col["of"], col["rules"]) for name, col in report["columns"].items()} == {
        name: (3, 3, []) for name in cc.CONFIGS}
    assert report["out"] == {"A": [], "B": []}
    sent = {(json.loads(s["body"])["model"], json.loads(s["body"]).get("output_config", {}).get("effort"))
            for s in report["sent"]}
    assert sent >= {("claude-opus-5-5", None), ("claude-opus-5-6", "high"), ("claude-fable-5-2", "high")}
    run = report["run"]
    assert run["status"] == "done" and run["reserved_usd"] == ev.COMPARE_LIMIT_USD
    assert all(sorted(r["order"]) == sorted(cc.CONFIGS) for r in run["roles"])
    assert all(r["packages"]["B"]["cv"]["effort"] == "high" and r["packages"]["base"]["cv"]["effort"] is None
               for r in run["roles"])
    assert sr.daily_usage()["usd"] == daily  # outside the daily budget: no via of the comparison counts there
    assert not any(cv_gen.drafts(ev.row(k)) or drafting.drafts(ev.row(k), "application") for k in world.values())


def test_the_key_is_read_only_after_the_maximum_is_in_the_file(world):
    run = cc.begin({"judge": "persona", "configs": cc.configs(), "cap": 3.0, "roles": []})
    assert cc.load()["reserved_usd"] == 3.0 and run["status"] == "running"
    report = compared(world)  # eval_caso's Store refuses to count a read made before the file held the maximum
    assert report["columns"]["base"]["rules"] == []


def test_a_call_that_would_pass_the_maximum_is_not_sent(world):
    events = []
    wire = replay(events)
    cfgs = cc.configs()
    proposal = {"judge": "persona", "configs": cfgs, "cap": 0.0001,
                "roles": [{"key": k, "company": "", "title": "", "profile": "", "score": 0} for k in world.values()]}
    run = cc.begin(proposal)
    rows = {k: (ev.row(k), ev.world()["result"]) for k in world.values()}
    cc.generate(run, rows, ev.TODAY, keys=caso.Keys(keychain=ev.Store(events, SECRET)), lock=threading.RLock(),
                api=lambda text, k, **kw: providers.call(text, k, wire, **kw))
    assert wire.sent == [] and events == []
    assert all("máximo" in p[s]["error"] for r in run["roles"] for p in r["packages"].values() for s in p)


def test_a_challenger_worse_than_today_on_a_column_is_out(world, monkeypatch):
    real = cc._one

    def worse(row, result, step, snapshot, sel, *a, **kw):
        entry = real(row, result, step, snapshot, sel, *a, **kw)
        if sel["model"] == "claude-fable-5-2":
            entry.update(flagged=2, cut=True, ok=False if step == "cv" else entry["ok"])
        return entry
    monkeypatch.setattr(cc, "_one", worse)
    out = compared(world)["out"]
    assert out["A"] == [] and {"guarda menos CV", "marca más líneas", "corta más respuestas"} <= set(out["B"])


# ---------- judging, picking and saving ----------
def finished(world, judge="persona", api=None):
    events = []
    wire = replay(events)
    proposal = {"judge": judge, "configs": cc.configs(), "cap": 5.0,
                "roles": [{"key": k, "company": "", "title": "", "profile": "", "score": 0} for k in world.values()]}
    run = cc.begin(proposal)
    rows = {k: (ev.row(k), ev.world()["result"]) for k in world.values()}
    send = api or (lambda text, k, **kw: providers.call(text, k, wire, **kw))
    cc.generate(run, rows, ev.TODAY, keys=caso.Keys(keychain=ev.Store(events, SECRET)), lock=threading.RLock(), api=send)
    return run, wire


def test_a_pick_becomes_the_roles_draft_and_none_saves_nothing(world):
    run, _ = finished(world)
    first, second = list(world.values())[:2]

    cc.pick(run, first, "B", ev.row(first))
    cc.pick(run, second, "none", ev.row(second))

    assert [d["model"] for d in cv_gen.drafts(ev.row(first))] == ["claude-fable-5-2"]
    assert [d["effort"] for d in drafting.drafts(ev.row(first), "application")] == ["high"]
    assert not cv_gen.drafts(ev.row(second)) and not drafting.drafts(ev.row(second), "application")
    with pytest.raises(ValueError):
        cc.pick(run, first, "A", ev.row(first))  # a role is chosen once


def test_a_judge_model_reads_each_role_twice_with_the_order_changed_and_both_must_agree(world, monkeypatch):
    monkeypatch.setattr(cc, "package_text", lambda role, name: f"label {name}")
    seen = []

    def api_for(target):
        events = []
        wire = replay(events)

        def api(text, key, **kw):
            if kw.get("system") != cc.JUDGE_SYSTEM:
                return providers.call(text, key, wire, **kw)
            seen.append(text)
            order = [part.split("\n")[1].split("label ")[1] for part in text.split("=== Paquete ")[1:]]
            return json.dumps({"best": str(order.index(target) + 1) if target in order else "none", "reason": "x"})
        return api
    run, _ = finished(world, "modelo", api_for("B"))
    assert [r["pick"] for r in run["roles"]] == ["B"] * 3 and len(seen) == 6
    assert seen[0] != seen[1] and all(r["readings"] == ["B", "B"] for r in run["roles"])
    assert all(cv_gen.drafts(ev.row(k)) for k in world.values())  # the judge's pick is installed like a person's

    run, _ = finished(world, "modelo", lambda t, k, **kw: json.dumps({"best": "1", "reason": "x"}) if kw.get("system") == cc.JUDGE_SYSTEM
                      else providers.call(t, k, replay([]), **kw))
    assert all(r["pick"] == "none" for r in run["roles"])  # "package 1" twice names two different packages


def test_the_button_saves_the_proposed_choice_with_its_effort_and_an_unoffered_model_refuses(world, monkeypatch):
    run, _ = finished(world)
    monkeypatch.setattr(cc, "B_WINS", 3)  # three invented roles stand in for nine
    for role in run["roles"]:
        role["pick"] = "B"
    assert cc.recommend(cc.tally(run)) == "B"
    monkeypatch.setattr(providers, "offers", lambda provider, model, use: False)
    with pytest.raises(ValueError, match="pendiente"):
        cc.apply(run)
    assert sr.selection("cv")["model"] == "claude-opus-5-5"
    monkeypatch.undo()
    monkeypatch.setattr(cc, "B_WINS", 3)

    assert cc.apply(run) == "B"
    assert sr.selection("cv") == {"provider": "anthropic", "model": "claude-fable-5-2", "effort": "high"}
    assert sr.selection("borradores")["model"] == "claude-fable-5-2"
    sr.set_selection("cv", "anthropic", "claude-opus-5-5")  # the picker saves no effort
    assert "effort" not in sr.selection("cv")


def test_the_command_prints_the_saved_count_and_calls_no_model(world, capsys, monkeypatch):
    assert cc.main([]) == 0 and "Sin comparación guardada" in capsys.readouterr().out
    run, _ = finished(world)
    monkeypatch.setattr(providers, "call", lambda *a, **k: pytest.fail("a model was called"))
    for role, choice in zip(run["roles"], ("B", "B", "base")):
        role["pick"] = choice
    cc.save(run)

    assert cc.main([]) == 0
    out = capsys.readouterr().out
    assert "3 vacantes juzgadas" in out and "B: 2 de 3" in out and "claude-fable-5-2 (high)" in out


# ---------- the screen ----------
def test_the_screen_is_in_the_laboratory_and_a_view_reads_no_key_and_calls_no_model(running, stub_credential_store, monkeypatch):
    b = running.browser
    monkeypatch.setattr(providers, "call", lambda *a, **k: pytest.fail("a model was called"))
    assert b.get("/comparar/modelos")[:2] == (303, {"Location": "/ajustes"}) or b.get("/comparar/modelos")[0] == 303
    sr.set_laboratory(True)
    documents.CV_ROOT.mkdir(parents=True, exist_ok=True)
    (documents.CV_ROOT / "maestro.md").write_text((ev.FIXTURES / "master.md").read_text(encoding="utf-8"), encoding="utf-8")
    reads = len(stub_credential_store.calls())

    status, _, page = b.get("/comparar/modelos")

    assert status == 200 and "Comparar modelos" in page and len(stub_credential_store.calls()) == reads
    assert "Anthropic" in page and "Gasto máximo" in page and "Fable 5.2" in page and "Opus 5.6" in page
    assert "Escribir y comparar" in page and page.count("Gasto máximo") == 2 and "esfuerzo alto" in page

    # The confirmation names the roles and models it showed: another set of roles is refused and nothing is reserved.
    b.post("/comparar/modelos/empezar", {"csrf": b.csrf("/comparar/modelos"), "confirma": "stale", "juez": "persona"})
    assert cc.load() is None and len(stub_credential_store.calls()) == reads


def test_the_choice_screen_shows_three_unnamed_packages_and_saves_the_pick_by_position(running):
    b = running.browser
    sr.set_laboratory(True)
    key = "https://job-boards.greenhouse.io/exampleco/jobs/4001001"
    package = lambda name: {"cv": {"ok": True, "text": f"cv of {name}", "saved": None},
                            "nota": {"ok": True, "text": f"note of {name}", "saved": None}}
    run = cc.begin({"judge": "persona", "configs": cc.configs(), "cap": 2.0,
                    "roles": [{"key": key, "company": "Example Co", "title": "Senior Program Manager", "profile": "test",
                               "score": 80}]})
    run["status"] = "done"
    run["roles"][0].update(order=["B", "base", "A"], packages={n: package(n) for n in cc.CONFIGS})
    cc.save(run)

    page = b.get("/comparar/modelos")[2]

    assert "Paquete 1" in page and "Paquete 3" in page and "Sin diferencia" in page
    for hidden in ("Fable", "Opus", "Sonnet", "Reto A", "Reto B", "Lo de hoy"):
        assert hidden not in page
    assert page.index("cv of B") < page.index("cv of base") < page.index("cv of A")
    assert b.post("/comparar/modelos/elegir", {"csrf": b.csrf("/comparar/modelos"), "k": key, "paquete": "2"})[0] == 303
    assert cc.load()["roles"][0]["pick"] == "base"
    page = b.get("/comparar/modelos")[2]
    assert "Cuál ganó" in page and "Propuesta: Reto A" in page
