#!/usr/bin/env python3
"""Which model writes the person's CV and note best: three configurations written for the same roles and judged blind.

    python3 -m tooling.cv_compare      prints the saved count; it never calls a model

Configurations, for the two uses that write a package (`cv` and `borradores`):
  base  what the person has chosen today (model and effort);
  A     providers.successor of each choice (today claude-opus-5-6 and claude-sonnet-5-6), effort high;
  B     claude-fable-5-2, effort high.
The screen «Comparar modelos» (cv_compare_ui.py) proposes the nine best-scored roles not yet applied to that have a
posting (three per profile at most), and after the person confirms (company, models, what is read, maximum spend) writes
three packages per role through the production path (cv_gen.draft, drafting.draft: datos.scrub, claims gates), keeps
them in a private file, and shows them unnamed, in random order. The person picks one per role or «sin diferencia»;
with judge `modelo`, JUDGE_MODEL reads each trio twice with the order changed and a role counts only when both
readings agree. The chosen package becomes that role's draft, with its normal review.

The maximum is the whole run's worst case (caso.bound for each call, plus the judge), held in the run's file before
the key is read, and its calls use vias outside second_reader.BUDGET_VIAS: the daily budget never sees them.
Nothing here writes a card, a report or any file outside second_reader.DIR. The same generation serves
`python3 -m tests.eval_caso --live --compare` on the invented search.
"""
import argparse
import datetime as dt
import json
import secrets
import sys

from tooling import (app_core as core, caso, cv_gen, datos, drafting, interview_coach as coach, providers,
                     recordings as rec, second_reader as sr, state_file)

USES = ("cv", "borradores")
STEP_USE = {"cv": "cv", "nota": "borradores"}
CONFIGS = ("base", "A", "B")
CHALLENGER_B = "claude-fable-5-2"
JUDGE_MODEL = "claude-opus-5-6"
EFFORT = "high"
ROLES = 9
PER_PROFILE = 3
B_WINS, A_WINS, BASE_MAX = 6, 6, 1
VIAS = {"cv": "comparar_cv", "nota": "comparar_nota", "juez": "comparar_juez"}
JUDGE_SYSTEM = (
    "Comparas paquetes de solicitud (CV y nota de presentación) escritos para una misma vacante. No sabes qué modelo "
    "escribió cada uno. Elige el paquete que mejor presenta a la persona para esa vacante: que el CV destaque lo que "
    "la vacante pide, que la nota sea específica y natural, y que nada suene inventado. Si no ves una diferencia "
    "clara, responde «none». Responde solo con el JSON pedido.")
JUDGE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["best", "reason"],
                "properties": {"best": {"type": "string", "enum": ["1", "2", "3", "none"]},
                               "reason": {"type": "string"}}}
JUDGE_OUTPUT = 600


# ---------- the configurations ----------
def configs():
    """-> {config: {use: {"provider", "model", "effort"}}} from the person's choices today."""
    base = {}
    for use in USES:
        sel = sr.strict_selection(use)
        if not providers.uses_key(sel["provider"]):
            raise ValueError("Comparar modelos necesita una clave de API en el uso del CV y de los borradores, "
                             "no tu plan de Claude.")
        base[use] = {"provider": sel["provider"], "model": sel["model"],
                     "effort": sel.get("effort") or providers.effort(use)}
    return {"base": base,
            "A": {use: {"provider": "anthropic", "model": providers.successor(sel["model"]) or sel["model"],
                        "effort": EFFORT} for use, sel in base.items()},
            "B": {use: {"provider": "anthropic", "model": CHALLENGER_B, "effort": EFFORT} for use in USES}}


def _sel(config, step):
    return config[STEP_USE[step]]


# ---------- which roles ----------
def choose(items):
    """The nine best-scored of `items` ({"key", "profile", "score", ...}), three per profile at most."""
    taken, out = {}, []
    for item in sorted(items, key=lambda x: (-x["score"], x.get("company") or "", x.get("title") or "")):
        if taken.get(item["profile"], 0) < PER_PROFILE:
            taken[item["profile"]] = taken.get(item["profile"], 0) + 1
            out.append(item)
    return out[:ROLES]


def candidates(profiles):
    """Roles not yet applied to that have a posting, scored as Decidir scores them: undecided ones and those set
    to Postular."""
    rows = core.undispositioned() + core.enriched(core.db_rows(
        "SELECT * FROM opportunities WHERE status='To Apply' ORDER BY rowid"))
    out = []
    for row in rows:
        if not row.get("jd_path"):
            continue
        try:
            _, result = core.score_row(row, profiles)
        except OSError:
            continue
        out.append({"key": row["key"], "company": row.get("company") or "", "title": row.get("title") or "",
                    "profile": result.get("profile") or "", "score": result["final_score"], "row": row,
                    "result": result})
    return out


# ---------- the plan the person confirms ----------
def judge_bound(jd_chars):
    """US$ worst case of the judge's two readings of one role: every byte of the posting and of three packages at the
    output ceiling, a token each."""
    price = providers.PRICES[JUDGE_MODEL]
    size = jd_chars + len(JUDGE_SYSTEM) + 3 * 2 * providers.DEFAULT_OUTPUT * 4 + 4096
    return 2 * (size * price[0] + JUDGE_OUTPUT * price[1]) / 1e6


def plan(items, cfgs, judge):
    """-> the proposal: each role with its snapshots, and the whole run's worst case in US$ (None when a model is
    unpriced). Raises ValueError when a role's text cannot be built."""
    roles, cap = [], 0.0
    for item in items:
        snaps = caso.plan(item["row"], item["result"], ["cv", "nota"])
        for cfg in cfgs.values():
            for step, snap in snaps.items():
                one = caso.bound(step, snap, _sel(cfg, step))
                if one is None:
                    return {"roles": [], "cap": None, "judge": judge, "configs": cfgs}
                cap += one
        if judge == "modelo":
            cap += judge_bound(_jd_size(item["row"]))
        roles.append({**{k: item[k] for k in ("key", "company", "title", "profile", "score")}, "snaps": snaps})
    return {"roles": roles, "cap": round(cap, 4), "judge": judge, "configs": cfgs,
            "confirm": rec.digest(json.dumps([[r["key"] for r in roles], cfgs], sort_keys=True))}


def _jd_size(row):
    try:
        with open(row["jd_path"], encoding="utf-8", errors="replace") as f:
            return len(f.read())
    except OSError:
        return 0


# ---------- the run's private file ----------
def _path():
    return sr.DIR / "comparar" / "corrida.json"


def load():
    """The saved run, or None; raises state_file.Unreadable when the file exists and cannot be read."""
    return state_file.read(_path(), None)


def save(run):
    state_file.write(_path(), json.dumps(run, ensure_ascii=False, indent=1))


def begin(proposal):
    """A new run from a confirmed proposal, its maximum already held in the file: nothing reads a key before this."""
    run = {"id": secrets.token_hex(6), "created": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "status": "running", "judge": proposal["judge"], "judge_model": JUDGE_MODEL, "configs": proposal["configs"],
           "reserved_usd": proposal["cap"], "spent_usd": 0.0, "error": "", "applied": "",
           "roles": [{"key": r["key"], "company": r["company"], "title": r["title"], "profile": r["profile"],
                      "score": r["score"], "order": [], "packages": {}, "pick": "", "readings": []}
                     for r in proposal["roles"]]}
    save(run)
    return run


# ---------- writing ----------
def _one(row, result, step, snapshot, sel, today, *, keys, lock, api, limit, spent):
    entry = {"step": step, "model": sel["model"], "effort": sel.get("effort"), "ok": False, "flagged": 0, "cut": False,
             "output_tokens": 0, "usd": 0.0, "error": "", "saved": None, "text": ""}
    if datos.scrub(snapshot["text"], datos.current()) != snapshot["text"]:
        entry["error"] = "El texto todavía lleva uno de tus datos de contacto; no salió."
        return entry
    bound = caso.bound(step, snapshot, sel)
    if bound is None or spent + bound > limit + 1e-9:
        entry["error"] = "El gasto máximo no alcanza para esta escritura; no salió."
        return entry
    try:
        key = keys.get(sel["provider"])
    except (ValueError, OSError) as exc:
        entry["error"] = str(exc)
        return entry
    used, seen, got = {}, {}, {}
    inner = caso._cv_gate(row) if step == "cv" else caso._draft_gate(row, result, step)

    def send(text, secret, *, usage, **kw):
        try:
            return (api or providers.call)(text, secret, usage=usage, **kw)
        finally:
            used.update(usage)

    def gate(saved):  # nothing is saved by the run itself: the answer is kept here, and the person's pick saves it
        got["saved"] = saved
        inner(saved, seen)
        return False
    try:
        if step == "cv":
            cv_gen.draft(row, result, snapshot, True, today, key=key, sel=sel, api=send, lock=lock, via=VIAS[step],
                         gate=gate)
        else:
            drafting.draft(row, result, "application", snapshot, True, today, key=key, sel=sel, api=send, lock=lock,
                           via=VIAS[step], gate=gate)
    except drafting.Refused:
        pass
    except (ValueError, OSError) as exc:
        entry["error"] = str(exc)
        entry["cut"] = "quedó incompleta" in str(exc)
    finally:
        entry["output_tokens"] = int(used.get("output_tokens") or 0)
        entry["usd"] = providers.cost(sel["model"], used) or 0.0
    saved = got.get("saved")
    if saved is not None:
        entry.update(saved=saved, ok=bool(seen.get("ok")) if step == "cv" else True,
                     flagged=int(seen.get("flagged") or 0) + int(seen.get("changes_failed") or 0)
                     + int(seen.get("questions_failed") or 0), text=_text(step, saved))
    return entry


def _text(step, saved):
    if step == "nota":
        return saved["output"]["cover_note"]
    head = cv_gen.header(cv_gen._masked(cv_gen.master_text(), datos.current()))
    return cv_gen.markdown(saved["output"], head)


def write_role(role, row, result, cfgs, today, *, keys, lock, api, limit, rng=None):
    """Write the role's three packages (each config's CV, then its note) into role['packages']; -> US$ spent."""
    snaps = caso.plan(row, result, ["cv", "nota"])
    total = sum(p[s]["usd"] for p in role["packages"].values() for s in p)
    for name in CONFIGS:
        package = {}
        for step in ("cv", "nota"):
            package[step] = _one(row, result, step, snaps[step], _sel(cfgs[name], step), today, keys=keys, lock=lock,
                                 api=api, limit=limit, spent=total)
            total += package[step]["usd"]
        role["packages"][name] = package
    order = list(CONFIGS)
    (rng or secrets.SystemRandom()).shuffle(order)
    role["order"] = order
    return total


# ---------- judging ----------
def package_text(role, name):
    package = role["packages"][name]
    cv = package["cv"]["text"] if package["cv"]["ok"] else "(no hubo CV que pasara las comprobaciones)"
    return f"CV:\n{cv}\n\nNota:\n{package['nota']['text'] or '(sin nota)'}"


def _reading(role, jd, order, key, lock, api):
    text = "Vacante:\n" + jd + "".join(f"\n\n=== Paquete {n} ===\n" + package_text(role, name)
                                       for n, name in enumerate(order, 1))
    text = datos.scrub(text, datos.current())
    used, parsed = {}, {}

    def check(answer):
        data = json.loads(answer)
        if data["best"] not in ("1", "2", "3", "none") or not isinstance(data["reason"], str):
            raise ValueError("bad")
        parsed.update(data)
        return answer
    def send(t, k, *, usage, **kw):
        try:
            return (api or providers.call)(t, k, usage=usage, **kw)
        finally:
            used.update(usage)
    try:
        coach.logged_call(text, key, via=VIAS["juez"], lock=lock, api=send, system=JUDGE_SYSTEM, max_tokens=JUDGE_OUTPUT, schema=JUDGE_SCHEMA, timeout=120,
            model=JUDGE_MODEL, validate=check)
    except (ValueError, OSError):
        return "none", 0.0
    finally:
        usd = providers.cost(JUDGE_MODEL, used) or 0.0
    return (order[int(parsed["best"]) - 1] if parsed.get("best") in ("1", "2", "3") else "none"), usd


def judge_role(role, jd, *, keys, lock, api):
    """Two readings with the order changed; the role goes to a config only when both pick it. -> US$ spent."""
    key = keys.get("anthropic")
    first, usd1 = _reading(role, jd, role["order"], key, lock, api)
    second, usd2 = _reading(role, jd, role["order"][::-1], key, lock, api)
    role["readings"] = [first, second]
    role["pick"] = first if first == second else "none"
    return usd1 + usd2


# ---------- the whole run ----------
def generate(run, rows, today, *, keys, lock, api=None, rng=None, limit=None):
    """Write and, with judge `modelo`, judge every role of `run`; `rows` maps key -> (row, result). Each role is saved
    as it ends. The run's maximum is already in its file (begin)."""
    limit = run["reserved_usd"] if limit is None else limit
    try:
        for role in run["roles"]:
            row, result = rows[role["key"]]
            write_role(role, row, result, run["configs"], today, keys=keys, lock=lock, api=api,
                       limit=limit - run["spent_usd"], rng=rng)
            run["spent_usd"] = _spent(run)
            if run["judge"] == "modelo":
                jd = core_jd(row)
                role["judge_usd"] = judge_role(role, jd, keys=keys, lock=lock, api=api)
                _install(role, role["pick"], row)
                run["spent_usd"] = _spent(run)
            save(run)
        run["status"] = "done"
    except Exception as exc:  # the page must say it failed, never hang on «escribiendo»
        from tooling import failures
        failures.record("worker model comparison", exc)
        run["status"], run["error"] = "failed", f"{type(exc).__name__}: {exc}"
        raise
    finally:
        run["spent_usd"] = _spent(run)
        save(run)
    return run


def core_jd(row):
    with open(row["jd_path"], encoding="utf-8", errors="replace") as f:
        return f.read()


def _spent(run):
    return sum(p[s]["usd"] for r in run["roles"] for p in r["packages"].values() for s in p) + \
        sum(r.get("judge_usd", 0.0) for r in run["roles"])


# ---------- the count and the rule ----------
def tally(run):
    counts = {name: 0 for name in (*CONFIGS, "none")}
    for role in run["roles"]:
        if role["pick"] in counts:
            counts[role["pick"]] += 1
    counts["judged"] = sum(counts[name] for name in (*CONFIGS, "none"))
    counts["total"] = len(run["roles"])
    return counts


def recommend(counts):
    """B with 6 or more wins; else A with 6 or more, or with the base at 1 or fewer; else None."""
    if counts["judged"] < counts["total"]:
        return None
    if counts["B"] >= B_WINS:
        return "B"
    if counts["A"] >= A_WINS or counts["base"] <= BASE_MAX:
        return "A"
    return None


def pick(run, key, choice, row):
    """Record the person's choice for a role; a config's package becomes that role's draft (its normal review)."""
    role = next((r for r in run["roles"] if r["key"] == key), None)
    if role is None or role["pick"] or not role["order"] or choice not in (*CONFIGS, "none"):
        raise ValueError("No puedo guardar esa elección.")
    _install(role, choice, row)
    role["pick"] = choice
    save(run)


def _install(role, choice, row):
    """The chosen package becomes the role's draft: the CV only if it passed its gate, the note as production saves it."""
    if choice == "none":
        return
    package = role["packages"][choice]
    if package["cv"]["ok"] and package["cv"]["saved"]:
        cv_gen._store(row, package["cv"]["saved"])
    if package["nota"]["saved"]:
        drafting._store(row, package["nota"]["saved"])


def apply(run):
    """Save the recommended configuration as the person's choice for both uses (second_reader.set_selection)."""
    choice = recommend(tally(run))
    if choice is None:
        raise ValueError("La medición no propone cambiar nada.")
    for use in USES:
        cfg = run["configs"][choice][use]
        if not providers.offers(cfg["provider"], cfg["model"], use):
            raise ValueError(f"{providers.model_name(cfg['model'])} todavía no se ofrece para este uso; "
                             "queda pendiente ofrecerlo.")
    for use in USES:
        cfg = run["configs"][choice][use]
        sr.set_selection(use, cfg["provider"], cfg["model"], cfg.get("effort"))
    run["applied"] = choice
    save(run)
    return choice


# ---------- the printed count ----------
def summary(run):
    if not run:
        return "Sin comparación guardada."
    counts = tally(run)
    out = [f"Comparación {run['created']}: juez {run['judge']}, {counts['judged']} de {counts['total']} vacantes juzgadas, "
           f"gasto US${run['spent_usd']:.2f} de US${run['reserved_usd']:.2f}"]
    for name in CONFIGS:
        models = " / ".join(f"{run['configs'][name][use]['model']}"
                            + (f" ({run['configs'][name][use]['effort']})" if run["configs"][name][use].get("effort") else "")
                            for use in USES)
        out.append(f"  {name}: {counts[name]} de {counts['total']} · {models}")
    out.append(f"  sin diferencia: {counts['none']}")
    out.append(f"Propuesta: {recommend(counts) or 'ninguna (nada cambia)'}" + (f" · guardada: {run['applied']}" if run["applied"] else ""))
    return "\n".join(out)


def main(argv=None):
    argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0]).parse_args(argv)
    try:
        print(summary(load()))
    except state_file.Unreadable:
        print("No pude leer la comparación guardada.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
