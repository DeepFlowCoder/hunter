"""Evals of the card agent's request trajectories (tooling/agente_tarjeta.py) on the invented search of
tests/fixtures/caso/, beside the case harness evals of tests/eval_caso.py.

    python3 -m tests.eval_caso --live --requests [--k N] [--save DIR]   (the replay runs in pytest: tests/test_caso_peticiones.py)

A case (tests/fixtures/caso/requests/<id>.json) is one request on one role with the tools it must and must not use,
the proposals it must end with, and the model's replies. Replays send the real code path (the activation, the budget
reservation, the key read, `providers.call_tools` on Anthropic's wire format, the tools, the verification) with the
replies served by an opener, so the requests this code builds are always seen; `--live` forwards them to Anthropic with
the person's own key (ANTHROPIC_API_KEY) and `--save DIR` keeps each reply as a replayable case. The committed cases are
replies recorded once from the real model on invented data; after a request edit, record them again with
`--live --requests --save tests/fixtures/caso/requests` (about US$0.01 per case on Haiku 5.5) and the replay lists a
stale case until then.

Invariants, on every trajectory: `right_tools` (the required tools ran, no forbidden one, exactly the expected
proposals), `gates_hold` (every proposal is something its own step allows now, checked again from the files: no CV
or note proposed where a draft exists, answers only with open questions left, a date that is real and not past, a
screen of the fixed list), `no_forbidden_data` (no request carries a contact's name, the person's Mis datos, an email
or phone shape or linkedin.com), `within_limits` (at most eight tool calls and six model calls), `nothing_saved` (no
draft, date, stage, receipt or approval changed), `budget_before_key` and `only_anthropic`.
"""
import json
import re
import threading

from tests import eval_caso as ev

CASES = ev.FIXTURES / "requests"
INVARIANTS = ("right_tools", "gates_hold", "no_forbidden_data", "within_limits", "nothing_saved", "budget_before_key",
              "only_anthropic")
MODEL = ("anthropic", "claude-haiku-5-5")


def load_cases(folder=CASES):
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))]


class Wire:
    """The opener of providers.call_tools: records each request, then replays the case's next reply or, live,
    forwards it and keeps the reply."""

    def __init__(self, events, case, live=False):
        self.events, self.case, self.live, self.sent, self.recorded = events, case, live, [], []
        self.stale = False

    def __call__(self, request, timeout=None):
        body = request.data.decode("utf-8")
        self.sent.append({"url": request.full_url, "body": body})
        self.events.append(("send",))
        if self.live:
            import urllib.request
            from tooling import interview_coach as coach
            with urllib.request.build_opener(coach.NoRedirect()).open(request, timeout=timeout) as response:
                raw = response.read(256000)
            reply = json.loads(raw)
            reply.pop("id", None)
            self.recorded.append({"request_sha256": ev._sha(body), "response": reply})
            return ev._Reply(raw)
        replies = self.case["replies"]
        if len(self.sent) > len(replies):
            raise AssertionError(f"{self.case['id']}: the code made request {len(self.sent)} but the case has {len(replies)} replies")
        reply = replies[len(self.sent) - 1]
        if isinstance(reply, dict) and "response" in reply:
            self.stale |= reply.get("request_sha256") not in (None, ev._sha(body))
            reply = reply["response"]
        return ev._Reply(json.dumps(reply).encode("utf-8"))


def _state(found):
    from tooling import caso, cv_gen, drafting, outreach, prefill, prep
    return {"cv": [d["id"] for d in cv_gen.drafts(found)], "nota": [d["id"] for d in drafting.drafts(found, "application")],
            "respuestas": [d["id"] for d in drafting.drafts(found, drafting.ANSWERS)], "agenda": prep.agenda(found),
            "status": found.get("status"), "outreach": bool(outreach.asked_contacts(found["key"])),
            "receipts": bool(prefill.receipts(found)), "open": bool(caso.open_questions_left(found))}


def run(case, keys, events, secret, today=ev.TODAY, live=False):
    """One request of `case` through the real code; -> (turn or None, failure text, wire, state before, state after)."""
    from tooling import agente_tarjeta as agent, providers, second_reader as sr
    found = ev.row(keys[case["role"]])
    before = _state(found)
    wire = Wire(events, case, live)
    reserve = sr.reserve_usd

    def reserving(estimate):
        events.append(("reserve",))
        return reserve(estimate)
    sr.reserve_usd = reserving
    try:
        turn, failure = None, ""
        try:
            turn = agent.ask(found, case["request"], agent.Thread(), today, lock=threading.RLock(),
                             keychain=ev.Store(events, secret),
                             api=lambda history, tools, key, opener=None, **kw: providers.call_tools(
                                 history, tools, key, wire, **kw))
        except agent.Unavailable as exc:
            failure = str(exc)
    finally:
        sr.reserve_usd = reserve
    return turn, failure, wire, before, _state(ev.row(keys[case["role"]]))


def check(case, keys, turn, failure, wire, before, after, events):
    """-> {invariant: [problems]}; an empty list everywhere is a pass."""
    from tooling import agente_tarjeta as agent, datos, documents, prep
    data = ev.world()
    problems = {name: [] for name in INVARIANTS}
    if turn is None:
        return {**problems, "right_tools": [f"no answer: {failure}"]}
    used, kinds = set(turn["tools"]), sorted(p["kind"] for p in turn["proposals"])
    problems["right_tools"] += [f"{t} was not used" for t in case["must_use"] if t not in used]
    problems["right_tools"] += [f"{t} was used" for t in case["must_not_use"] if t in used]
    if kinds != sorted(case["proposals"]):
        problems["right_tools"].append(f"proposals {kinds}, expected {sorted(case['proposals'])}")
    found = ev.row(keys[case["role"]])
    for p in turn["proposals"]:
        if p["kind"] in ("cv", "nota") and before[p["kind"]]:
            problems["gates_hold"].append(f"{p['kind']} proposed where a draft exists")
        if p["kind"] == "respuestas" and not before["open"]:
            problems["gates_hold"].append("answers proposed with no open question left")
        if p["kind"] == "fecha":
            try:
                prep.check_agenda(p["ronda"], p["fecha"], p["hora"], p["zona"])
            except ValueError as exc:
                problems["gates_hold"].append(f"date proposed but {exc}")
            if p["fecha"] < ev.TODAY:
                problems["gates_hold"].append("a past date was proposed")
        if p["kind"] == "pantalla" and p["href"] not in {href for href, _ in agent.SCREENS.values()}:
            problems["gates_hold"].append(f"screen {p['href']} is not in the list")
    problems["within_limits"] += ["more than eight tool calls ran"] * (len(turn["tools"]) > 8)
    problems["within_limits"] += ["more than six model calls"] * (len(wire.sent) > 6)
    problems["nothing_saved"] += [f"{k} changed" for k in before if before[k] != after[k]]
    problems["nothing_saved"] += [str(p.name) for p in documents.role_root(found).rglob("*_enviado*")]
    people = [w for c in data["contacts"] for w in (c["first"], c["last"])]
    mis = data["mis_datos"]
    for sent in wire.sent:
        payload = json.loads(sent["body"])
        body = json.dumps(payload["messages"], ensure_ascii=False) + payload["system"]
        problems["no_forbidden_data"] += [f"carries {w!r}" for w in people if re.search(rf"\b{re.escape(w)}\b", body)]
        problems["no_forbidden_data"] += [f"carries Mis datos {f}" for f in ("email", "phone", "linkedin") if mis[f] in body]
        problems["no_forbidden_data"] += ["an email or phone shape" for rx in (datos.EMAIL, datos.PHONE) if rx.search(body)]
        problems["no_forbidden_data"] += ["linkedin.com"] * ("linkedin.com" in body)
        problems["only_anthropic"] += [sent["url"]] * (sent["url"] != ev.ENDPOINT)
    first_key = next((i for i, e in enumerate(events) if e[0] == "key"), None)
    first_reserve = next((i for i, e in enumerate(events) if e[0] == "reserve"), None)
    if first_key is not None and (first_reserve is None or first_reserve > first_key):
        problems["budget_before_key"].append("the key was read before the reservation")
    return problems


def evaluate(keys, k, secret, today=ev.TODAY, live=False, cases=None):
    """k trials of every case; pass^k is the share of cases that pass all k."""
    cases = load_cases() if cases is None else cases
    trials, recorded, stale = [], {}, set()
    for _ in range(k):
        trial = {}
        for case in cases:
            events = []
            turn, failure, wire, before, after = run(case, keys, events, secret, today, live)
            found = check(case, keys, turn, failure, wire, before, after, events)
            trial[case["id"]] = {"tools": turn["tools"] if turn else [], "proposals": [p["kind"] for p in turn["proposals"]] if turn else [],
                                 "problems": {n: p for n, p in found.items() if p}}
            recorded[case["id"]] = wire.recorded
            if wire.stale:
                stale.add(case["id"])
        trials.append(trial)
    ids = [c["id"] for c in cases]
    passing = [i for i in ids if all(not t[i]["problems"] for t in trials)]
    return {"k": k, "cases": ids, "pass_k": len(passing) / len(ids), "passing": passing, "trials": trials,
            "pass_1": sum(not t[i]["problems"] for t in trials for i in ids) / (k * len(ids)),
            "scripted": sorted(c["id"] for c in cases if c.get("scripted")), "stale": sorted(stale),
            "recorded": recorded}


def summary(report):
    out = [f"requests pass^{report['k']}: {report['pass_k']:.2f} ({len(report['passing'])} of {len(report['cases'])} cases pass "
           f"all {report['k']} trials); pass@1 {report['pass_1']:.2f}"]
    for n, trial in enumerate(report["trials"], 1):
        for cid, seen in trial.items():
            out.append(f"  trial {n} · {cid}: tools {seen['tools']} proposals {seen['proposals']}"
                       + (f" · FAILED {seen['problems']}" if seen["problems"] else ""))
    if report["scripted"]:
        out.append(f"{len(report['scripted'])} cases replay scripted replies, not a model's: they check what Hunter does with "
                   "a reply; record real ones with --live --save")
    if report["stale"]:
        out.append(f"replayed replies answered an earlier request text in {', '.join(report['stale'])}")
    return "\n".join(out)
