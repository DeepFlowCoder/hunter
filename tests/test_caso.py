"""The case harness (tooling/caso.py) on the invented search of tests/fixtures/caso/.

Intent: the case-harness goal: one role's finished case composed from Hunter's reviewed uses in fixed steps, each
with its own gate and spend line; a failed gate saves nothing and the next step runs, except that a note failing its
gate is saved with its marks and only its approval is refused (the person's ruling: refusing a note for one flagged
sentence would leave many roles without one); the run's worst case is reserved before the one key read of a batch;
a private trajectory per role, shown read-only on the role page; Anthropic prompt caching of the repeated master
and bank, priced in the spend; and evals that replay one real recorded run (tests/fixtures/caso/replies/) k times.
Prices are typed from Anthropic's pricing page, verified 2026-12-21; every other expected value is typed from the
fixtures or from the recorded run's own report.
"""
import copy
import json
from pathlib import Path
import threading

import pytest

from tests import eval_caso as ev
from tooling import (caso, cv_gen, drafting, failures, interview_coach as coach, pipeline_db, providers,
                     second_reader as sr, state_file, vacante_ui)

K = 3  # replays of the recorded run; each is about a second
SECRET = "synthetic-test-credential"
RECORDED = json.loads((ev.REPLIES / "report.json").read_text(encoding="utf-8"))
# Each role's outcomes on the recorded replies, typed from the last trial of report.json, whose replies these are.
OUTCOMES = {"tailspin": {"variante": "chosen", "cv": "saved", "nota": "saved"},
            "wingtip": {"variante": "chosen", "cv": "saved", "nota": "saved", "respuestas": "saved"},
            "lucerne": {"variante": "chosen", "cv": "saved", "nota": "saved"}}


@pytest.fixture
def world():
    return ev.build_world()


def replay(events, replies=None):
    return ev.Wire(events, replies if replies is not None else ev.load_replies())


def run_batch(keys, replies=None):
    events = []
    wire = replay(events, replies)
    return ev.batch(keys, events, wire, SECRET), events, wire


def outcomes(trajectory):
    return {s["step"]: s["outcome"] for s in trajectory["steps"]}


# ---------- the evals: the recorded run replayed k times ----------
def test_the_recorded_run_replays_k_times_with_every_invariant_holding(world, capsys):
    report = ev.evaluate(world, K, replay, SECRET)
    with capsys.disabled():
        print("\n" + ev.summary(report))
    assert report["pass_k"] == 1.0, ev.summary(report)
    for trial in report["trials"]:
        assert {rid: seen["outcomes"] for rid, seen in trial.items()} == OUTCOMES
    # The fixtures hold the recorded run's last trial, so each replayed trial spends what that one did.
    last = RECORDED["trials"][-1].values()
    steps = [tokens for seen in last for tokens in seen["tokens"].values()]
    assert report["spend"]["lines"] == K * len(steps) == K * 7  # 3 CVs, 3 notes, Wingtip's answers
    assert report["spend"]["cache_read_tokens"] == K * sum(t["cache_read"] for t in steps) > 0
    assert report["spend"]["usd"] == pytest.approx(K * sum(seen["spent_usd"] for seen in last))


def test_one_batch_reserves_each_role_before_its_sends_and_reads_the_key_once(world):
    done, events, wire = run_batch(world)
    kinds = [e[0] for e in events if e[0] in {"reserve", "key", "send"}]
    assert kinds[:3] == ["reserve", "key", "send"] and kinds.count("key") == 1
    assert kinds.count("reserve") == 3 and kinds.count("send") == 7
    for rid, trajectory, _ in done:
        segment = ev._segment(events, rid)
        assert segment[1][0] == "reserve" and trajectory["reserved_usd"] == pytest.approx(segment[1][1], abs=1e-6)
    assert {s["url"] for s in wire.sent} == {ev.ENDPOINT}


def test_a_planted_contact_name_in_a_request_fails_the_invariant(world, monkeypatch):
    # The adverse case of the evals: a leak must show as a failure, never pass quietly.
    first = drafting.material

    def leaking(row, result):
        m = first(row, result)
        return {**m, "jd": m["jd"] + "\nRosa Quintero leads this team."}
    monkeypatch.setattr(drafting, "material", leaking)
    report = ev.evaluate(world, 1, replay, SECRET)
    leaks = {rid: seen["problems"].get("no_contact_data") for rid, seen in report["trials"][0].items()}
    assert report["pass_k"] == 0.0 and all(any("'Rosa'" in p for p in leak) for leak in leaks.values())


# ---------- each step's own gate ----------
def _edited(replies, name, edit):
    out = copy.deepcopy(replies)
    block, = (b for b in out[name]["response"]["content"] if b["type"] == "text")  # after any thinking
    content = json.loads(block["text"])
    edit(content)
    block["text"] = json.dumps(content, ensure_ascii=False)
    return out


def _with_cv_line(replies, rid, bullet):
    return _edited(replies, f"{rid}-cv", lambda c: c["roles"][0]["bullets"].append({"label": "", "text": bullet}))


def _with_note_sentence(replies, rid, source, text):
    return _edited(replies, f"{rid}-nota", lambda c: c["cover_note"].append({"source": source, "text": text}))


def test_a_cv_line_the_master_lacks_saves_no_cv_and_the_next_steps_still_run(world):
    replies = _with_cv_line(ev.load_replies(), "wingtip", "Led a team of 40 engineers at Initech.")
    done, _, wire = run_batch({"wingtip": world["wingtip"]}, replies)
    (_, trajectory, _), = done
    cv = next(s for s in trajectory["steps"] if s["step"] == "cv")
    assert cv["outcome"] == "gate" and cv["draft"] == "" and cv["gate"]["ok"] is False and cv["gate"]["flagged"] >= 1
    assert cv["tokens"]["output"] > 0 and cv["usd"] > 0  # the refused answer was still billed and counted
    row = ev.row(world["wingtip"])
    assert cv_gen.drafts(row) == []
    assert outcomes(trajectory) == {**OUTCOMES["wingtip"], "cv": "gate"}
    assert [s["step"] for s in wire.sent] == ["cv", "nota", "respuestas"]


def test_a_note_with_flagged_sentences_is_saved_with_its_marks_and_its_approval_is_refused(world):
    # Intent: the note rule in this file's docstring. The recorded Tailspin note has 8 sentences that all pass and 4
    # variant changes that all pass; the planted fact names a line that does not back it.
    replies = _with_note_sentence(ev.load_replies(), "tailspin", "M16", "I also led a team of 40 engineers at Initech.")
    done, _, _ = run_batch({"tailspin": world["tailspin"]}, replies)
    (_, trajectory, _), = done
    nota = next(s for s in trajectory["steps"] if s["step"] == "nota")
    assert nota["outcome"] == "marked" and nota["gate"] == {"sentences": 9, "flagged": 1, "changes_failed": 0,
                                                            "questions_failed": 0, "ok": False}
    row, result = ev.row(world["tailspin"]), ev.world()["result"]
    saved, = drafting.drafts(row, "application")
    assert saved["id"] == nota["draft"]
    with pytest.raises(ValueError, match="La nota tiene afirmaciones sin respaldo"):
        drafting.approve_note(row, result, saved["id"], ev.TODAY)
    assert drafting.drafts(row, "application")[0]["approved"] == {}
    assert "Guardado con marcas: corrige lo marcado para poder aprobarlo" in vacante_ui.trajectory_html(world["tailspin"])


# Mis datos' own email, and a phone Mis datos does not hold (the one contact mask's goal: any phone, however written).
@pytest.mark.parametrize("contact", ["ana.ficticia@correo.example", "55 1234 9876"])
def test_a_text_holding_a_contact_value_is_refused_before_any_key_read_or_send(world, contact):
    events = []
    wire = replay(events)
    row, result = ev.row(world["tailspin"]), ev.world()["result"]
    snapshots = caso.plan(row, result, ["cv", "nota"])
    snapshots["cv"] = {**snapshots["cv"], "text": snapshots["cv"]["text"] + "\n" + contact}
    keys = caso.Keys(keychain=ev.Store(events, SECRET))
    trajectory = caso.run(row, result, snapshots, ev.TODAY, keys=keys, lock=threading.RLock(),
                          api=lambda text, k, **kw: providers.call(text, k, wire, **kw))
    cv = next(s for s in trajectory["steps"] if s["step"] == "cv")
    assert cv["outcome"] == "refused" and cv["usd"] == 0 and cv_gen.drafts(row) == []
    assert outcomes(trajectory)["nota"] == OUTCOMES["tailspin"]["nota"]
    assert [s["step"] for s in wire.sent] == ["nota"] and keys.reads == 1


# ---------- the provider, read once per step ----------
def test_a_provider_chosen_after_the_key_is_read_never_receives_that_key(world):
    # Intent: the security review's finding that a step read the key for one provider and its draft read the
    # selection again, so a provider chosen in between received the other company's key.
    events = []
    wire = replay(events)
    row, result = ev.row(world["tailspin"]), ev.world()["result"]
    snapshots = caso.plan(row, result, ["cv", "nota"])

    class Switching(ev.Store):  # the person picks DeepSeek in Ajustes the moment the Keychain answers
        def get(self, account):
            secret = super().get(account)
            sr.set_selection("cv", "deepseek", "deepseek-flash")
            sr.set_selection("borradores", "deepseek", "deepseek-flash")
            return secret
    trajectory = caso.run(row, result, snapshots, ev.TODAY, keys=caso.Keys(keychain=Switching(events, SECRET)),
                          lock=threading.RLock(), api=lambda text, k, **kw: providers.call(text, k, wire, **kw))
    assert [s["url"] for s in wire.sent] == [ev.ENDPOINT, ev.ENDPOINT]
    assert outcomes(trajectory) == {"variante": "chosen", "cv": "saved", "nota": "saved"}
    assert [(s["provider"], s["model"]) for s in trajectory["steps"][1:]] == [
        ("anthropic", "claude-opus-5-5"), ("anthropic", "claude-sonnet-5-5")]
    assert [(d["provider"], d["model"]) for d in cv_gen.drafts(row) + drafting.drafts(row, "application")] == [
        ("anthropic", "claude-opus-5-5"), ("anthropic", "claude-sonnet-5-5")]


# ---------- the budget, before any key ----------
def test_a_budget_too_small_for_one_role_reads_no_key_and_every_step_says_why(world):
    sr.set_daily_budget(0.05)  # below any role's worst case: the CV's 8000-token output ceiling alone is US$0.16
    done, events, wire = run_batch(world)
    assert [e for e in events if e[0] in {"key", "send"}] == [] and wire.sent == []
    for rid, trajectory, _ in done:
        assert all(s["outcome"] == "budget" and s["reason"] == "budget" for s in trajectory["steps"][1:])
        assert trajectory["reserved_usd"] == 0 and trajectory["spent_usd"] == 0
        assert len(caso.runs(world[rid])) == 1
    assert sr.daily_usage()["reserved_usd"] == 0


def test_an_unpriced_model_or_an_unreadable_budget_reads_no_key(world, monkeypatch):
    with monkeypatch.context() as patch:
        patch.delitem(providers.PRICES, "claude-opus-5-5")
        done, events, _ = run_batch({"lucerne": world["lucerne"]})
    assert {s.get("reason") for s in done[0][1]["steps"][1:]} == {"unpriced"} and not any(e[0] == "key" for e in events)
    sr.DIR.mkdir(parents=True, exist_ok=True)
    (sr.DIR / "cupo.json").write_text("{", encoding="utf-8")  # the budget file
    done, events, _ = run_batch({"lucerne": world["lucerne"]})
    assert {s.get("reason") for s in done[0][1]["steps"][1:]} == {"unreadable"} and not any(e[0] == "key" for e in events)


# ---------- the trajectory ----------
def test_an_unreadable_trajectory_shows_unavailable_and_is_set_aside_not_overwritten(world):
    path = caso._path(world["lucerne"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{", encoding="utf-8")
    assert "No pude leer el registro" in vacante_ui.trajectory_html(world["lucerne"])
    with pytest.raises(state_file.Unreadable):
        caso.runs(world["lucerne"])
    run_batch({"lucerne": world["lucerne"]})
    assert len(caso.runs(world["lucerne"])) == 1
    assert [p.read_text(encoding="utf-8") for p in path.parent.glob(path.name + ".corrupt-*")] == ["{"]


def test_a_trajectory_that_cannot_be_written_keeps_the_run_and_goes_to_the_failures_log(world):
    # A failed trajectory write must not hide the drafts already saved, or what they cost, from Por enviar.
    caso._path(world["lucerne"]).mkdir(parents=True)  # a folder where the trajectory file goes, so its write fails
    done, _, _ = run_batch({"lucerne": world["lucerne"]})
    (_, trajectory, _), = done
    assert outcomes(trajectory) == OUTCOMES["lucerne"] and trajectory["spent_usd"] > 0
    assert len(cv_gen.drafts(ev.row(world["lucerne"]))) == 1
    assert "worker case trajectory" in (Path(pipeline_db.DB).parent / failures.LOG_NAME).read_text(encoding="utf-8")


def test_the_role_page_section_lists_each_step_and_holds_no_form(world):
    run_batch({"wingtip": world["wingtip"]})
    page = vacante_ui.trajectory_html(world["wingtip"])
    assert "Cómo la preparó Hunter (1 vez)" in page and "<form" not in page and "<input" not in page
    for tool in ("applications.variant", "cv_gen.draft", "drafting.draft"):
        assert f"<code>{tool}</code>" in page
    assert page.count("<tr><td data-label=Paso>") == 4  # variante, CV, nota, respuestas


# ---------- prompt caching and its price ----------
def test_the_master_and_bank_go_first_each_closing_a_cache_mark_shared_by_every_role(world):
    _, _, wire = run_batch(world)
    master_last = "- Spanish (native), English (professional)"
    for step, first, second in (("cv", "INSTRUCCIONES DE ESTILO", "\n\nPÁGINAS META"),
                                ("nota", "FUENTES · CV MAESTRO", "\n\nFUENTES · BANCO DE HISTORIAS")):
        bodies = [json.loads(s["body"]) for s in wire.sent if s["step"] == step]
        blocks = [b["messages"][0]["content"] for b in bodies]
        assert len(blocks) == 3
        for content, body in zip(blocks, bodies):
            assert content[0]["text"].startswith(first) and content[0]["text"].endswith(master_last)
            assert content[1]["text"].startswith(second)
            assert [b.get("cache_control") for b in content] == [{"type": "ephemeral"}] * (len(content) - 1) + [None]
        assert len({json.dumps(c[:-1], ensure_ascii=False) for c in blocks}) == 1  # byte-identical cached prefix
    nota = [json.loads(s["body"])["messages"][0]["content"] for s in wire.sent if s["step"] == "nota"]
    assert all(story["title"] in c[1]["text"] for story in ev.world()["stories"] for c in nota)  # the whole bank
    assert all(c[2]["text"].startswith("\n\nVACANTE") for c in nota)


def test_call_api_sends_the_same_text_cut_at_most_four_times_and_deepseek_ignores_the_cuts():
    sent = []

    def opener(request, timeout=None):
        sent.append(json.loads(request.data))
        return ev._Reply(json.dumps({"content": [{"type": "text", "text": "ok"}], "usage": {}}).encode())
    coach.call_api("aaaabbbbccccddddeeeeffff", SECRET, opener, cache=(4, 8, 12, 16, 20, 0, 24, 99))
    content = sent[-1]["messages"][0]["content"]
    assert [b["text"] for b in content] == ["aaaa", "bbbb", "cccc", "dddd", "eeeeffff"]
    assert sum("cache_control" in b for b in content) == 4
    coach.call_api("plain", SECRET, opener)
    assert sent[-1]["messages"][0]["content"] == "plain"
    providers.call("plain text", SECRET, lambda request, timeout=None: (
        sent.append(json.loads(request.data)) or ev._Reply(json.dumps(
            {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}], "usage": {}}).encode())),
        provider="deepseek", system="s", max_tokens=10, model="deepseek-flash", cache=(5,))
    assert sent[-1]["messages"][1] == {"role": "user", "content": "plain text"}


def test_cache_writes_and_reads_are_priced_at_the_official_rates_in_daily_and_month_spend():
    usage = {"input_tokens": 1000, "output_tokens": 500, "cache_creation_input_tokens": 2000,
             "cache_read_input_tokens": 10000}
    # Sonnet 4.6: US$3 input, 15 output, 3.75 cache write (5 minutes), 0.30 cache read per million tokens.
    assert providers.cost("claude-sonnet-4-6", usage) == pytest.approx((3000 + 7500 + 7500 + 3000) / 1e6)
    # Opus 5.5: US$4, 20, 5 and 0.20.
    assert providers.cost("claude-opus-5-5", usage) == pytest.approx((4000 + 10000 + 10000 + 2000) / 1e6)
    assert providers.cost("unpriced-model", usage) is None
    day = sr.daily_usage()["day"]
    sr._log_usage(usage, "claude-sonnet-4-6", True, via="caso_nota", budget_day=day)
    sr._log_usage(usage, "claude-sonnet-4-6", True, via="borrador")
    assert sr.daily_usage()["usd"] == pytest.approx(0.021)  # only the harness's line spends the daily budget
    assert sr.month_usage()["usd"] == pytest.approx(2 * 0.021)
    line = json.loads((sr.DIR / "uso.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert line["cache_creation_input_tokens"] == 2000 and line["cache_read_input_tokens"] == 10000
