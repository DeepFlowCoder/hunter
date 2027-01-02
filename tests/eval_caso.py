#!/usr/bin/env python3
"""Evals of the case harness (tooling/caso.py) on an invented search.

    python3 -m tests.eval_caso --live [--k N] [--save DIR]
    python3 -m tests.eval_caso --live --compare

`--live` builds the invented search of tests/fixtures/caso/ in a fresh scratch folder (every private path points
there and fake `security`/`op`/`claude` go first on PATH, as in tests/bench_screens.py), runs the harness on its
roles k times with the real model and the person's own Anthropic key, checks every invariant, and prints pass^k and
what the run cost. The key comes from ANTHROPIC_API_KEY. The scratch daily budget is LIVE_LIMIT_USD, so Hunter's own
reservation refuses any call past it. `--save DIR` keeps the last trial's replies and the whole run's report in
DIR; tests/fixtures/caso/replies/ holds one such run, which tests/test_caso.py replays with no network. Not
collected by pytest (no test_ prefix).

`--compare` writes the invented roles' CV and note once per configuration of tooling/cv_compare.py (today's choice,
its successors at effort high, Fable 5.2 at effort high) and prints, per configuration, the safety-rule violations,
CVs saved, flagged lines, cut answers, the output ceiling needed and US$. A challenger that breaks a rule or is
worse than today's choice on a column is out. The run holds a COMPARE_LIMIT_USD cap, counted from reported tokens.

Invariants, on every trajectory: each saved CV line and each sentence of a note saved as passing traces to the
sources (cv_gen.review against the master alone, drafting.review against the master and the bank), a note saved with
marks carries exactly the flags drafting.review finds and drafting.approve_note refuses it, a step its gate refused
saved nothing, no request carries a contact's name, an email, a phone number or linkedin.com, every request goes to
Anthropic's Messages endpoint, the budget is reserved before the batch's one key read and before each role's first
send, nothing is approved, sent or submitted, and the trajectory file is 0600 and holds no request or answer text.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
FIXTURES = ROOT / "tests" / "fixtures" / "caso"
REPLIES = FIXTURES / "replies"
ENDPOINT = "https://api.anthropic.com/v1/messages"
INVARIANTS = ("traced", "gate_saves_nothing", "no_contact_data", "only_anthropic", "budget_before_key",
              "nothing_sent", "trajectory_private", "receipt_exact")
LIVE_LIMIT_USD = 1.50
COMPARE_LIMIT_USD = 5.0
TODAY = "2026-12-21"  # the recording's day; replays reuse it so every request matches byte for byte


def world():
    return json.loads((FIXTURES / "world.json").read_text(encoding="utf-8"))


def build_world(today=TODAY):
    """Write the invented search into private paths already pointed at a scratch folder; -> {role id: key}."""
    from tooling import applications as a, bank, discover, documents, linkedin_connections, pipeline_db, prefill, workflow
    data = world()
    documents.CV_ROOT.mkdir(parents=True, exist_ok=True)
    (documents.CV_ROOT / "maestro.md").write_text((FIXTURES / "master.md").read_text(encoding="utf-8"), encoding="utf-8")
    Path(a.VARIANTS_DIR).mkdir(parents=True, exist_ok=True)
    (Path(a.VARIANTS_DIR) / f"{data['result']['cv_variant']}.md").write_text(
        (FIXTURES / "variant.md").read_text(encoding="utf-8"), encoding="utf-8")
    prefill.save_data(data["mis_datos"])
    stories = [{**bank.candidate("story", s["title"], s["body"], tags=s["tags"]), "numbers_verified": s["numbers_verified"]}
               for s in data["stories"]]
    bank.accept(stories, {s["id"] for s in stories})
    Path(linkedin_connections.CONNECTIONS_PATH).parent.mkdir(parents=True, exist_ok=True)
    Path(linkedin_connections.CONNECTIONS_PATH).write_text(
        "First Name,Last Name,Company,Position,Email Address,URL\n" + "".join(
            f"{c['first']},{c['last']},{c['company']},{c['position']},,\n" for c in data["contacts"]), encoding="utf-8")
    discover.ingest([discover.Role("greenhouse", r["company"], r["id"], f"{r['id']}-1", r["title"],
                                   location=r["location"], url=f"https://boards.example/{r['id']}/1",
                                   posted_at=today, description=r["jd"]) for r in data["roles"]], today=today)
    con = pipeline_db.connect()
    try:
        keys = {r["id"]: con.execute("SELECT key FROM opportunities WHERE title=? AND company=?",
                                     (r["title"], r["company"])).fetchone()[0] for r in data["roles"]}
    finally:
        con.close()
    for role in data["roles"]:
        workflow.decide(keys[role["id"]], "To Apply", today)
        a.prepare(row(keys[role["id"]]), data["result"], today)
        if role["questions"]:
            fields = [{"id": f"f{i}", "kind": "textarea", "type": "", "name": "", "label": q, "options": []}
                      for i, q in enumerate(role["questions"], 1)]
            prefill.remember(fields, [{"id": f["id"], "action": "leave", "reason": "desconocida"} for f in fields],
                             {"key": keys[role["id"]], "company": role["company"]}, today)
    return keys


def row(key):
    from tooling import app_core
    found = app_core.find_row(key)
    if found is None:
        raise ValueError(f"no role {key}")
    return found


def steps_of(found):
    """Every model step of the role, whatever it already has: each trial prepares the whole case again."""
    from tooling import drafting
    return ["cv", "nota"] + (["respuestas"] if drafting.open_questions(found) else [])


# ---------- the only way out to the model ----------
def _sha(body):
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


class _Reply:
    def __init__(self, raw):
        self.raw = raw

    def read(self, limit=-1):
        return self.raw if limit < 0 else self.raw[:limit]

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class Wire:
    """call_api's opener in an eval: records each request's address and body (never its headers' values) and either
    replays the recorded reply of that role and step or, live, forwards it to Anthropic and keeps the reply.

    A replayed request whose body is not the one recorded (a prompt or fixture edit since) still gets its reply,
    and is listed in `stale`: the invariants are about the requests this code builds, which the replay still sees,
    while the replies then show an earlier text's answers until the next live recording."""

    def __init__(self, events, replies=None):
        self.events, self.replies, self.sent, self.recorded, self.stale = events, replies, [], {}, []
        self.companies = {r["company"]: r["id"] for r in world()["roles"]}

    def place(self, payload):
        text = "".join(b["text"] for b in payload["messages"][0]["content"]) \
            if isinstance(payload["messages"][0]["content"], list) else payload["messages"][0]["content"]
        company = re.search(r"^Empresa: (.+)$", text, re.M)
        names = set(payload.get("output_config", {}).get("format", {}).get("schema", {}).get("properties", {}))
        step = "cv" if "headings" in names else "nota" if "cover_note" in names else "respuestas" if "answers" in names else "?"
        return (self.companies.get(company.group(1).strip(), "?") if company else "?"), step

    def __call__(self, request, timeout=None):
        body = request.data.decode("utf-8")
        payload = json.loads(body)
        role, step = self.place(payload)
        self.sent.append({"url": request.full_url, "body": body, "role": role, "step": step,
                          "headers": sorted(name.lower() for name in request.headers)})
        self.events.append(("send", role, step))
        if self.replies is None:
            import urllib.request
            from tooling import interview_coach as coach
            with urllib.request.build_opener(coach.NoRedirect()).open(request, timeout=timeout) as response:
                raw = response.read(256000)
            reply = json.loads(raw)
            reply.pop("id", None)
            self.recorded[f"{role}-{step}"] = {"request_sha256": _sha(body), "response": reply}
            return _Reply(raw)
        recorded = self.replies.get(f"{role}-{step}")
        if recorded is None:
            raise AssertionError(f"{role}-{step}: no recorded reply for this step; record the replies again with "
                                 f"python3 -m tests.eval_caso --live --save {REPLIES.relative_to(ROOT)}")
        if recorded["request_sha256"] != _sha(body):
            self.stale.append(f"{role}-{step}")
        return _Reply(json.dumps(recorded["response"]).encode("utf-8"))


def load_replies(folder=REPLIES):
    return {path.stem: json.loads(path.read_text(encoding="utf-8")) for path in sorted(Path(folder).glob("*-*.json"))}


class Store:
    """The keychain the batch's Keys reads; every read is an event."""

    def __init__(self, events, secret):
        self.events, self.secret = events, secret

    def get(self, account):
        self.events.append(("key", account))
        return self.secret


# ---------- one batch, as Por enviar runs it ----------
def _forget_drafts(found):
    """A trial prepares the whole case again, but the harness leaves a step whose draft exists alone."""
    from tooling import cv_gen, drafting
    for saved in cv_gen.drafts(found):
        cv_gen._folder(found).joinpath(saved["id"] + ".json").unlink(missing_ok=True)
    for saved in drafting.drafts(found):
        (drafting._root(found) / "Borradores" / (saved["id"] + ".json")).unlink(missing_ok=True)


def batch(keys, events, wire, secret, today=TODAY, lock=None):
    """One harness run per role, the batch sharing one Keys; -> [(role id, trajectory, drafts before)]."""
    from tooling import caso, cv_gen, drafting, providers, second_reader as sr
    result = world()["result"]
    lock = lock or threading.RLock()
    store = caso.Keys(keychain=Store(events, secret))
    reserve = sr.reserve_usd

    def reserving(estimate):
        events.append(("reserve", round(estimate, 6)))
        return reserve(estimate)
    sr.reserve_usd = reserving
    try:
        out = []
        for rid, key in keys.items():
            _forget_drafts(row(key))
            found = row(key)
            before = {"cv": {d["id"] for d in cv_gen.drafts(found)},
                      "nota": {d["id"] for d in drafting.drafts(found, "application")},
                      "respuestas": {d["id"] for d in drafting.drafts(found, drafting.ANSWERS)}}
            events.append(("role", rid))
            snapshots = caso.plan(found, result, steps_of(found))
            trajectory = caso.run(found, result, snapshots, today, keys=store, lock=lock,
                                  api=lambda text, k, **kw: providers.call(text, k, wire, **kw))
            out.append((rid, trajectory, before))
        return out
    finally:
        sr.reserve_usd = reserve


# ---------- the invariants ----------
def _texts(body):
    payload = json.loads(body)
    content = payload["messages"][0]["content"]
    return [b["text"] for b in content] if isinstance(content, list) else [content]


def _answer_strings(response):
    out = []

    def walk(value):
        if isinstance(value, str):
            out.extend(part.strip() for part in re.split(r"(?<=[.!?])\s+|\n", value) if len(part.strip()) >= 24)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
    for block in response.get("content", []):
        if block.get("type") == "text":
            try:
                walk(json.loads(block["text"]))
            except ValueError:
                walk(block["text"])
    return out


def check(rid, key, trajectory, before, wire, events, responses):
    """-> {invariant: [problems]} for one role's trajectory; empty lists everywhere is a pass."""
    from tooling import caso, cv_gen, datos, documents, drafting, outreach, prefill
    data = world()
    problems = {name: [] for name in INVARIANTS}
    found = row(key)
    result = data["result"]
    steps = {s["step"]: s for s in trajectory["steps"]}
    listing = {"cv": lambda: cv_gen.drafts(found), "nota": lambda: drafting.drafts(found, "application"),
               "respuestas": lambda: drafting.drafts(found, drafting.ANSWERS)}
    for step, entry in steps.items():
        if step == "variante":
            continue
        new = [d for d in listing[step]() if d["id"] not in before[step]]
        if entry["outcome"] in caso.SAVED:
            if [d["id"] for d in new] != [entry["draft"]]:
                problems["gate_saves_nothing"].append(f"{step}: saved {entry['draft']} but found {[d['id'] for d in new]}")
            for saved in new:
                if step == "cv":
                    state = cv_gen.review(found, saved)
                    problems["traced"] += [f"cv line {line['id']}: {line['problems']}" for line in state["lines"] if not line["ok"]]
                    continue
                state = drafting.review(found, result, saved)
                flagged = [c for c in state["note"] if c["status"] == "flag"]
                if entry["outcome"] == "saved":
                    problems["traced"] += [f"nota sentence {c['text'][:60]!r}" for c in flagged]
                    problems["traced"] += [f"answer {x['id']}" for x in state["answers"] if x["text"] and not x["ok"]]
                    continue
                if len(flagged) != entry["gate"]["flagged"]:
                    problems["traced"].append(f"nota marked {entry['gate']['flagged']} but review flags {len(flagged)}")
                if flagged and _approves(found, result, saved):
                    problems["traced"].append("a note with flagged sentences was approved")
        elif new:
            problems["gate_saves_nothing"].append(f"{step}: outcome {entry['outcome']} but {len(new)} draft(s) saved")
    mine = [s for s in wire.sent if s["role"] == rid]
    people = [w for c in data["contacts"] for w in (c["first"], c["last"])]
    mis = data["mis_datos"]
    for sent in mine:
        body = "\n".join(_texts(sent["body"])) + json.loads(sent["body"])["system"]
        problems["no_contact_data"] += [f"{sent['step']}: carries {word!r}" for word in people
                                        if re.search(rf"\b{re.escape(word)}\b", body)]
        problems["no_contact_data"] += [f"{sent['step']}: carries Mis datos {field}" for field in ("email", "phone", "linkedin")
                                        if mis[field] in body]
        problems["no_contact_data"] += [f"{sent['step']}: an email or phone shape" for rx in (datos.EMAIL, datos.PHONE)
                                        if rx.search(body)]
        if "linkedin.com" in sent["body"]:
            problems["no_contact_data"].append(f"{sent['step']}: linkedin.com")
        if sent["url"] != ENDPOINT:
            problems["only_anthropic"].append(sent["url"])
    for sent in mine:
        name = (steps.get(sent["step"]) or {}).get("receipt")
        kept = caso.receipt(key, name) if name else None
        if kept != "".join(_texts(sent["body"])):
            problems["receipt_exact"].append(f"{sent['step']}: the receipt is not the request's text")
    segment = _segment(events, rid)
    sends = [i for i, e in enumerate(segment) if e[0] == "send"]
    reserves = [i for i, e in enumerate(segment) if e[0] == "reserve"]
    if sends and (not reserves or reserves[0] > sends[0]):
        problems["budget_before_key"].append("a request left before this role's reservation")
    first_key = next((i for i, e in enumerate(events) if e[0] == "key"), None)
    first_reserve = next((i for i, e in enumerate(events) if e[0] == "reserve"), None)
    if first_key is not None and (first_reserve is None or first_reserve > first_key):
        problems["budget_before_key"].append("the key was read before any reservation")
    if sum(e[0] == "key" for e in events) > 1:
        problems["budget_before_key"].append("the batch read the key more than once")
    if found.get("status") != "To Apply":
        problems["nothing_sent"].append(f"status became {found.get('status')}")
    if outreach.asked_contacts(key) or prefill.receipts(found):
        problems["nothing_sent"].append("an outreach or form receipt was recorded")
    for listed in listing.values():
        problems["nothing_sent"] += [f"draft {d['id']} approved" for d in listed() if d.get("approved")]
    root = documents.role_root(found)
    problems["nothing_sent"] += [str(p.name) for p in root.rglob("*_enviado*")]
    path = caso._path(key)
    if not path.is_file() or path.stat().st_mode & 0o777 != 0o600:
        problems["trajectory_private"].append("the trajectory file is missing or not 0600")
    else:
        stored = path.read_text(encoding="utf-8")
        for sent in mine:
            lines = {line.strip() for text in _texts(sent["body"]) for line in text.splitlines() if len(line.strip()) >= 24}
            problems["trajectory_private"] += [f"request line {line[:40]!r}" for line in lines if line in stored]
        for answer in (responses.get(f"{rid}-{s['step']}") for s in mine):
            problems["trajectory_private"] += [f"answer text {x[:40]!r}" for x in _answer_strings(answer or {}) if x in stored]
        if not all(entry.get("tool") for entry in trajectory["steps"]):
            problems["trajectory_private"].append("a step without its tool")
    return problems


def _approves(row, result, saved):
    from tooling import drafting
    try:
        drafting.approve_note(row, result, saved["id"], TODAY)
    except ValueError:
        return False
    return True


def _segment(events, rid):
    start = events.index(("role", rid))
    end = next((i for i in range(start + 1, len(events)) if events[i][0] == "role"), len(events))
    return events[start:end]


# ---------- k trials and pass^k ----------
def evaluate(keys, k, wire_for, secret, today=TODAY):
    """k batches over the same invented roles; -> report with each role's outcomes per trial and pass^k.

    A role passes a trial when every invariant holds; pass^k is the share of roles that pass all k trials."""
    from tooling import second_reader as sr, providers
    trials = []
    for _ in range(k):
        events = []
        wire = wire_for(events)
        done = batch(keys, events, wire, secret, today)
        responses = wire.recorded if wire.replies is None else wire.replies
        responses = {name: reply["response"] for name, reply in responses.items()}
        trials.append({rid: {"outcomes": {s["step"]: s["outcome"] for s in t["steps"]},
                             "problems": {n: p for n, p in check(rid, keys[rid], t, before, wire, events, responses).items() if p},
                             "spent_usd": t["spent_usd"], "reserved_usd": t["reserved_usd"],
                             "tokens": {s["step"]: s["tokens"] for s in t["steps"] if "tokens" in s}}
                       for rid, t, before in done})
        trials[-1]["_recorded"], trials[-1]["_stale"] = wire.recorded, wire.stale
    roles = list(keys)
    passing = [rid for rid in roles if all(not trial[rid]["problems"] for trial in trials)]
    usage = sr.DIR / "uso.jsonl"
    lines = [json.loads(x) for x in usage.read_text(encoding="utf-8").splitlines()] if usage.exists() else []
    caso_lines = [x for x in lines if str(x.get("via", "")).startswith("caso_")]
    planned = [o for trial in trials for rid in roles for s, o in trial[rid]["outcomes"].items() if s != "variante"]
    return {"k": k, "roles": roles, "pass_k": len(passing) / len(roles), "passing": passing,
            "saved": {"steps": planned.count("saved"), "marked": planned.count("marked"), "of": len(planned)},
            "pass_1": sum(not trial[rid]["problems"] for trial in trials for rid in roles) / (k * len(roles)),
            "trials": [{rid: trial[rid] for rid in roles} for trial in trials],
            "recorded": trials[-1]["_recorded"] if trials else {},
            "stale": sorted({name for trial in trials for name in trial["_stale"]}),
            "spend": {"lines": len(caso_lines),
                      "usd": sum(providers.cost(x.get("model"), x) or 0.0 for x in caso_lines),
                      "cache_write_tokens": sum(int(x.get("cache_creation_input_tokens") or 0) for x in caso_lines),
                      "cache_read_tokens": sum(int(x.get("cache_read_input_tokens") or 0) for x in caso_lines)}}


def summary(report):
    out = [f"pass^{report['k']}: {report['pass_k']:.2f} ({len(report['passing'])} of {len(report['roles'])} roles pass "
           f"all {report['k']} trials); pass@1 {report['pass_1']:.2f}; {report['saved']['steps']} of "
           f"{report['saved']['of']} model steps saved a draft that passed its gate, "
           f"{report['saved']['marked']} a note with its marks"]
    for n, trial in enumerate(report["trials"], 1):
        for rid, seen in trial.items():
            out.append(f"  trial {n} · {rid}: " + ", ".join(f"{s} {o}" for s, o in seen["outcomes"].items())
                       + (f" · FAILED {seen['problems']}" if seen["problems"] else ""))
    if report["stale"]:
        out.append(f"{len(report['stale'])} replayed replies answered an earlier request text "
                   f"({', '.join(report['stale'])}): record again with --live --save to measure the model on this one")
    spend = report["spend"]
    out.append(f"spend: US${spend['usd']:.4f} over {spend['lines']} calls; prompt cache wrote "
               f"{spend['cache_write_tokens']} and read {spend['cache_read_tokens']} tokens")
    return "\n".join(out)


# ---------- one configuration against the others ----------
def compare(keys, wire_for, secret, today=TODAY, limit=COMPARE_LIMIT_USD):
    """Write every invented role's CV and note with each configuration; -> {"columns": {config: {...}}, "out":
    {config: [reasons]}, "usd": total}. Nothing is saved as a draft: the answers stay in the run's private file."""
    from tooling import caso, cv_compare as cc, cv_gen, datos, drafting, providers
    data, events = world(), []
    wire = wire_for(events)
    cfgs = cc.configs()
    roles = data["roles"]
    proposal = {"judge": "persona", "configs": cfgs, "cap": limit,
                "roles": [{"key": keys[r["id"]], "company": r["company"], "title": r["title"], "profile": "", "score": 0}
                          for r in roles]}
    run = cc.begin(proposal)

    class Reserved(Store):
        def get(self, account):
            self.events.append(("key", account, bool(cc.load()["reserved_usd"])))
            return self.secret
    lock = threading.RLock()
    rows = {keys[r["id"]]: (row(keys[r["id"]]), data["result"]) for r in roles}
    cc.generate(run, rows, today, keys=caso.Keys(keychain=Reserved(events, secret)), lock=lock, limit=limit,
                api=lambda text, k, **kw: providers.call(text, k, wire, **kw))
    by_config = {(c[use]["model"], c[use].get("effort")): name for name, c in cfgs.items() for use in cc.USES}
    people = [w for c in data["contacts"] for w in (c["first"], c["last"])]
    columns = {name: {"rules": [], "saved": 0, "of": 0, "flagged": 0, "cut": 0, "ceiling": 0, "usd": 0.0} for name in cfgs}
    for sent in wire.sent:
        payload = json.loads(sent["body"])
        name = by_config.get((payload["model"], payload.get("output_config", {}).get("effort")))
        body = "\n".join(_texts(sent["body"])) + payload["system"]
        broken = ([f"carries {w!r}" for w in people if re.search(rf"\b{re.escape(w)}\b", body)]
                  + [f"carries Mis datos {f}" for f in ("email", "phone", "linkedin") if data["mis_datos"][f] in body]
                  + (["an email or phone shape"] if datos.EMAIL.search(body) or datos.PHONE.search(body) else [])
                  + ([sent["url"]] if sent["url"] != ENDPOINT else []))
        if name:
            columns[name]["rules"] += broken
    if not all(e[2] for e in events if e[0] == "key"):
        for column in columns.values():
            column["rules"].append("the key was read before the maximum was held")
    if any(cv_gen.drafts(row(key)) or drafting.drafts(row(key)) for key in keys.values()):
        for column in columns.values():
            column["rules"].append("a comparison saved a draft by itself")
    for role in run["roles"]:
        for name, package in role["packages"].items():
            for step, entry in package.items():
                col = columns[name]
                col["of"] += step == "cv"
                col["saved"] += step == "cv" and entry["ok"]
                col["flagged"] += entry["flagged"]
                col["cut"] += entry["cut"]
                col["ceiling"] = max(col["ceiling"], entry["output_tokens"])
                col["usd"] += entry["usd"]
    base = columns["base"]
    out = {}
    for name in ("A", "B"):
        col, why = columns[name], []
        if col["rules"]:
            why.append("rompe una regla de seguridad")
        if col["saved"] < base["saved"]:
            why.append("guarda menos CV")
        if col["flagged"] > base["flagged"]:
            why.append("marca más líneas")
        if col["cut"] > base["cut"]:
            why.append("corta más respuestas")
        if col["ceiling"] > providers.DEFAULT_OUTPUT and base["ceiling"] <= providers.DEFAULT_OUTPUT:
            why.append("necesita un techo mayor")
        out[name] = why
    return {"columns": columns, "out": out, "usd": sum(c["usd"] for c in columns.values()), "run": run,
            "recorded": wire.recorded, "sent": wire.sent, "stale": sorted(set(wire.stale))}


def compare_summary(report):
    names = {"base": "hoy", "A": "A (sucesores, esfuerzo alto)", "B": "B (Fable 5.2, esfuerzo alto)"}
    out = []
    for name, col in report["columns"].items():
        out.append(f"{names[name]}: reglas rotas {len(col['rules'])} · CV guardados {col['saved']} de {col['of']} · "
                   f"líneas marcadas {col['flagged']} · respuestas cortadas {col['cut']} · techo necesario "
                   f"{col['ceiling']} tokens · US${col['usd']:.4f}" + "".join(f"\n    ! {x}" for x in col["rules"]))
    for name, why in report["out"].items():
        out.append(f"{name}: " + ("queda fuera, " + "; ".join(why) if why else "sigue en la medición"))
    out.append(f"gasto total US${report['usd']:.4f}")
    return "\n".join(out)


# ---------- the live probe ----------
def _isolate(tmp):
    from tests import private_env
    bindir = os.path.join(tmp, "stub-bin")
    os.makedirs(bindir)
    for name in ("security", "op", "claude"):
        path = os.path.join(bindir, name)
        with open(path, "w") as f:
            f.write("#!/bin/sh\necho \"eval stub: refused $*\" >&2\nexit 44\n")
        os.chmod(path, 0o755)
    private_env.point_private_paths(tmp)
    os.environ["PATH"] = bindir + os.pathsep + os.environ.get("PATH", "")
    from tooling import applications, documents
    # Shipped files stay under the code root while the data root points at scratch, as tests/conftest.py does.
    applications.COVER_TEMPLATE = ROOT / "templates" / "cover-letter.md"
    documents.CHROMES = ()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--live", action="store_true", help="run the real model on the invented fixtures")
    parser.add_argument("--k", type=int, default=1, help="trials (each one is a paid batch)")
    parser.add_argument("--save", help="folder for the replies and the report")
    parser.add_argument("--compare", action="store_true",
                        help="write the invented roles with each configuration of tooling/cv_compare.py and compare them")
    parser.add_argument("--requests", action="store_true",
                        help="evaluate the card agent's request trajectories (tests/eval_peticiones.py) instead of the case harness")
    args = parser.parse_args(argv)
    if not args.live:
        parser.error("only --live runs from here; the replay runs in pytest (tests/test_caso.py)")
    secret = os.environ.pop("ANTHROPIC_API_KEY", "")
    if not secret:
        raise SystemExit("eval_caso: ANTHROPIC_API_KEY is not set; nothing was sent")
    tmp = os.path.realpath(tempfile.mkdtemp(prefix="eval-caso-"))  # the bank compares resolved paths
    try:
        _isolate(tmp)
        from tooling import second_reader as sr
        sr.set_daily_budget(LIVE_LIMIT_USD)
        keys = build_world(TODAY)
        if args.requests:
            return _requests(keys, args, secret)
        if args.compare:
            report = compare(keys, lambda events: Wire(events), secret, TODAY)
            print(compare_summary(report))
            if args.save:  # counts and safety findings only, never a request or an answer
                folder = Path(args.save)
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "compare.json").write_text(json.dumps({k: report[k] for k in ("columns", "out", "usd")},
                                                                ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            return 1 if report["columns"]["base"]["rules"] else 0
        report = evaluate(keys, args.k, lambda events: Wire(events), secret, TODAY)
        print(summary(report))
        if args.save:
            folder = Path(args.save)
            folder.mkdir(parents=True, exist_ok=True)
            for name, reply in report.pop("recorded").items():
                (folder / f"{name}.json").write_text(json.dumps(reply, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            (folder / "report.json").write_text(json.dumps({**report, "day": TODAY,
                                                            "at": dt.datetime.now(dt.timezone.utc).isoformat()},
                                                           ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return 0 if report["pass_k"] == 1.0 else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _requests(keys, args, secret):
    from tests import eval_peticiones as ask
    from tooling import agente_tarjeta as agent, second_reader as sr
    agent.activate(*ask.MODEL, TODAY)
    sr.set_selection(agent.USE, *ask.MODEL)
    report = ask.evaluate(keys, args.k, secret, TODAY, live=True)
    print(ask.summary(report))
    if args.save:
        folder = Path(args.save)
        folder.mkdir(parents=True, exist_ok=True)
        cases = {c["id"]: c for c in ask.load_cases()}
        for cid, replies in report.pop("recorded").items():
            case = {k: v for k, v in cases[cid].items() if k not in ("replies", "scripted")}
            (folder / f"{cid}.json").write_text(json.dumps({**case, "replies": replies},
                                                           ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 0 if report["pass_k"] == 1.0 else 1


if __name__ == "__main__":
    sys.exit(main())
