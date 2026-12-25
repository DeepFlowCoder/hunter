"""One role's finished case, prepared by composing Hunter's reviewed uses in fixed steps; no model chooses them.

Steps, always in this order: `variante` (applications.variant: the winning profile's CV variant, no model; while that
variant is missing the master stands in for it, drafting.edited_cv), `cv` (cv_gen.draft: the tailored CV), `nota`
(drafting.draft, kind application: the cover note and the changes to the variant or the master standing in) and
`respuestas` (drafting.draft, kind answers) only when the extension recorded open questions no draft answers yet.
A step whose draft already exists, or that another run of the same role is preparing, is not planned again.

Each model step keeps its own gate and its own spend line in uso.jsonl (`via` caso_cv, caso_nota, caso_respuestas,
all in second_reader.BUDGET_VIAS). The gate runs on the model's answer before anything is saved: the CV with no
line its master does not back (cv_gen.review, claims.check strict), the note with no untraced sentence and every
change and question quoting the posting verbatim (drafting.review), the answers with no untraced sentence. A
failed CV or answers gate saves nothing for that step; a note that fails its gate is saved with its marks
(outcome `marked`), as a note drafted from its own screen is, and drafting.approve_note refuses it while a
sentence stays flagged. Either way the next step still runs. Before any send the exact reviewed text is refused if
it still holds contact data (datos.scrub, the one contact mask, would change it).

The whole run's worst case is reserved against the daily money budget before the Keychain is read, as
agente_key.reserve does, and released after every step logged what it spent; a batch reads each provider's key at
most once (`Keys`). Each run leaves its trajectory in a private file per role (state_file.write, 0600): step,
tool, input hashes, gate result, model, tokens and cost; never the prompt, the model's text or a key. The text each
step sends is kept apart as a receipt (private file per step, named by the trajectory, pruned with its run) before
the key is used, so the person can open exactly what the model received; a step whose receipt cannot be kept sends
nothing.
"""
import datetime as dt
import json
import re
import secrets
import threading

try:
    import applications as a
    import cv_gen
    import datos
    import drafting
    import failures
    import providers
    import recordings as rec
    import second_reader as sr
    import state_file
except ImportError:
    from tooling import (applications as a, cv_gen, datos, drafting, failures, providers, recordings as rec,
                         second_reader as sr, state_file)

STEPS = ("cv", "nota", "respuestas")
KIND = {"nota": "application", "respuestas": drafting.ANSWERS}
USE = {"cv": cv_gen.USE, "nota": "borradores", "respuestas": "borradores"}
VIA = {step: f"caso_{step}" for step in STEPS}
TOOL = {"variante": "applications.variant", "cv": "cv_gen.draft", "nota": "drafting.draft",
        "respuestas": "drafting.draft"}
SAVED = ("saved", "marked")
KEEP = 10  # runs kept per role
REASONS = {"budget": "El presupuesto diario no alcanza para la reserva de esta vacante; puedes subirlo en "
                     "Ajustes → Claude y gastos.",
           "unpriced": "Sin precio conocido para un modelo elegido o uno usado hoy; elige otro en Ajustes → Claude y "
                       "gastos.",
           "unreadable": "No pude leer el archivo de presupuesto; no llamé al modelo ni gasté nada."}
OFF = "El caso, listo se apagó o cambió el modelo de un paso mientras se preparaba; este paso no salió."


# ---------- what a role still needs, and the exact text of each step ----------
def open_questions_left(row):
    """The role's open questions no answers draft covers yet; none without a posting or anything pending."""
    try:
        questions = drafting.open_questions(row)
        have = {q["pid"] for d in drafting.drafts(row, drafting.ANSWERS) for q in d["questions"].values()}
    except (ValueError, OSError):
        return []
    return questions if row.get("jd_path") and any(q["pid"] not in have for q in questions) else []


def needed(row):
    """The model steps this role still lacks, in order."""
    if not row.get("jd_path"):
        return []
    return [step for step, wanted in (("cv", not cv_gen.drafts(row)),
                                      ("nota", not drafting.drafts(row, "application")),
                                      ("respuestas", bool(open_questions_left(row)))) if wanted]


def plan(row, result, steps=None):
    """-> {step: snapshot}: the exact reviewed text of each step; raises ValueError when the role cannot go."""
    return {step: cv_gen.preview(row, result) if step == "cv" else drafting.preview(row, result, KIND[step])
            for step in (needed(row) if steps is None else steps)}


def _call_shape(step):
    return (cv_gen.SYSTEM, cv_gen.SCHEMA, cv_gen.MAX_OUTPUT) if step == "cv" else \
        (drafting.SYSTEM, drafting.schema(KIND[step]), drafting.MAX_OUTPUT)


def bound(step, snapshot, sel=None):
    """US$ worst case of one step: every input byte a token written to the prompt cache, the whole output ceiling."""
    sel = sel or sr.strict_selection(USE[step])
    system, schema, ceiling = _call_shape(step)
    return sr.reservation_estimate(snapshot["text"], sel["model"], system=system, schema=schema, max_output=ceiling,
                                   cached=sel["provider"] == "anthropic")


def worst_case(snapshots, sels=None):
    """US$ the run reserves before reading a key, or None when a chosen model is unpriced."""
    total = 0.0
    for step, snapshot in snapshots.items():
        one = bound(step, snapshot, (sels or {}).get(step))
        if one is None:
            return None
        total += one
    return total


# ---------- the key, once per batch ----------
class Keys:
    """The person's keys for one batch: each provider's is read at most once, a failed read included, and only
    asked for once a role's budget is reserved. Each key comes back as providers.Key, naming its provider, so the
    transport refuses it for any other."""

    def __init__(self, keychain=None):
        self.keychain, self.reads, self._read = keychain, 0, {}

    def get(self, provider):
        if provider not in self._read:
            self.reads += 1
            try:
                self._read[provider] = (providers.api_key(provider, self.keychain), None)
            except (ValueError, OSError) as exc:
                self._read[provider] = (None, exc)
        key, failure = self._read[provider]
        if failure is not None:
            raise failure
        return key

    def forget(self):
        self._read.clear()


# ---------- the gates, each on the answer before it is saved ----------
def _cv_gate(row):
    def gate(saved, seen):
        state = cv_gen.review(row, saved)
        seen.update(ok=not state["blocked"], lines=len(state["lines"]),
                    flagged=sum(not line["ok"] for line in state["lines"]))
        return seen["ok"]
    return gate


def _draft_gate(row, result, step):
    def gate(saved, seen):
        state = drafting.review(row, result, saved)
        if step == "nota":
            seen.update(sentences=len(state["note"]), flagged=sum(c["status"] == "flag" for c in state["note"]),
                        changes_failed=sum(not c["ok"] for c in state["changes"]),
                        questions_failed=sum(not q["ok"] for q in state["questions"]))
            seen["ok"] = not (seen["flagged"] or seen["changes_failed"] or seen["questions_failed"])
            return True  # saved with its marks: approval, not saving, is where a flagged note stops
        seen.update(answers=len(state["answers"]), empty=sum(not x["text"] for x in state["answers"]),
                    flagged=sum(bool(x["text"]) and not x["ok"] for x in state["answers"]))
        seen["ok"] = not seen["flagged"]
        return seen["ok"]
    return gate


# ---------- one run ----------
_flight, _flight_lock = set(), threading.Lock()  # (role, step) pairs some run is preparing right now


def _claim(row, snapshots):
    """The planned steps this run may still take: those the role lacks and no other run is preparing. With
    "al postular" on, Postular starts a worker for a role while Por enviar's batch plans the same one; whichever
    claims a step first pays for it once and the other leaves it."""
    with _flight_lock:
        stale = set(snapshots) - set(needed(row))
        taken = {step for step in snapshots if (row["key"], step) in _flight}
        mine = [step for step in snapshots if step not in stale and step not in taken]
        _flight.update((row["key"], step) for step in mine)
    return mine


def sent(step):
    """True when a step's request reached the model and was answered: it spent tokens or reached its gate. A step the
    provider refused (revoked key, no credit, no network) kept a receipt but spent nothing."""
    return step.get("outcome") in (*SAVED, "gate") or any((step.get("tokens") or {}).values())


def _tokens(usage):
    return {"input": int(usage.get("input_tokens") or 0), "output": int(usage.get("output_tokens") or 0),
            "cache_write": int(usage.get("cache_creation_input_tokens") or 0),
            "cache_read": int(usage.get("cache_read_input_tokens") or 0)}


def _step(row, result, step, snapshot, today, *, sel, keys, lock, hist, api, budget_day, receipts=None):
    entry = {"step": step, "tool": TOOL[step], "model": sel["model"], "provider": sel["provider"],
             "inputs": {"request": snapshot["text_hash"], "system": rec.digest(_call_shape(step)[0])},
             "gate": None, "tokens": _tokens({}), "usd": 0.0, "draft": "", "outcome": ""}
    if datos.scrub(snapshot["text"], datos.current()) != snapshot["text"]:
        entry.update(outcome="refused", error="El texto todavía lleva uno de tus datos de contacto; no salió.")
        return entry
    try:
        key = keys.get(sel["provider"])
    except (ValueError, OSError) as exc:
        entry.update(outcome="error", error=str(exc))
        return entry
    if receipts is not None:  # the exact text that goes out, kept before the send so a failed send still shows it
        try:
            entry["receipt"] = receipts(step, snapshot["text"])
        except OSError as exc:
            failures.record("worker case receipt", exc)
            entry.update(outcome="error", error="No pude guardar el recibo de lo que saldría; no salió nada.")
            return entry
    spent, seen = {}, {}

    def send(text, secret, *, usage, **kw):  # logged_call logs `usage`; the trajectory keeps its own copy
        try:
            return (api or providers.call)(text, secret, usage=usage, **kw)
        finally:
            spent.update(usage)
    gate = _cv_gate(row) if step == "cv" else _draft_gate(row, result, step)

    def passes(saved):
        return gate(saved, seen)
    try:
        if step == "cv":
            saved = cv_gen.draft(row, result, snapshot, True, today, key=key, sel=sel, api=send, lock=lock,
                                 via=VIA[step], budget_day=budget_day, gate=passes)
        else:
            saved = drafting.draft(row, result, KIND[step], snapshot, True, today, hist=hist, key=key, sel=sel,
                                   api=send, lock=lock, via=VIA[step], budget_day=budget_day, gate=passes)
    except drafting.Refused:
        entry["outcome"] = "gate"
    except (ValueError, OSError) as exc:  # transport, answer shape and changed-source failures say why themselves
        entry.update(outcome="error", error=str(exc))
    else:
        entry.update(outcome="saved" if seen["ok"] else "marked", draft=saved["id"])
    finally:
        entry["tokens"] = _tokens(spent)
        entry["usd"] = providers.cost(sel["model"], spent) or 0.0
    entry["gate"] = seen or None
    return entry


def run(row, result, snapshots, today, *, keys, lock, hist=(), api=None, trigger="por_enviar", allow=None):
    """Prepare one role from its reviewed `snapshots` ({step: snapshot}); -> the run's trajectory, also saved.

    Each step's provider and model are read once, before the reservation, and that same selection prices the
    reservation, picks the key and makes the call: a model chosen in Ajustes while the run goes on cannot get a
    key read for the one before it. The worst case of every planned step is reserved first; without it nothing is
    read or sent and every step records why. Steps run in STEPS order; one failing never stops the next.
    `allow(step, sel)` is asked before each step reads a key (caso_auto: the activation still names that model); a
    False refuses that step and every one after it."""
    trajectory = {"id": secrets.token_hex(6), "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                  "trigger": trigger, "variant": a.variant(row, result), "reserved_usd": 0.0, "spent_usd": 0.0,
                  "steps": []}
    variant, base = drafting.edited_cv(trajectory["variant"], drafting.read_master())
    trajectory["steps"].append({"step": "variante", "tool": TOOL["variante"], "inputs": {
        "profile": rec.digest(str(result.get("profile") or "")), "lane": rec.digest(str(result.get("lane") or ""))},
        "gate": {"ok": True}, "variant_hash": rec.digest(variant), "base": base, "outcome": "chosen"})
    mine = _claim(row, snapshots)
    try:
        return _run(row, result, trajectory, {step: snapshots[step] for step in STEPS if step in mine}, today,
                    keys=keys, lock=lock, hist=hist, api=api, allow=allow)
    finally:
        with _flight_lock:
            _flight.difference_update((row["key"], step) for step in mine)


def _run(row, result, trajectory, ordered, today, *, keys, lock, hist, api, allow):
    if not ordered:  # every planned step is already saved or in another run's hands
        return trajectory
    sels = {step: sr.strict_selection(USE[step]) for step in ordered}
    estimate = worst_case(ordered, sels)
    with lock:
        token, reason = (None, "unpriced") if estimate is None else sr.reserve_usd(estimate)
    if token is None:
        reason = reason or "unreadable"
        for step in ordered:
            trajectory["steps"].append({"step": step, "tool": TOOL[step], "outcome": "budget", "reason": reason,
                                        "error": REASONS[reason]})
        _keep(row, trajectory, lock)
        return trajectory
    trajectory["reserved_usd"] = estimate
    try:
        stopped = False
        for step, snapshot in ordered.items():
            stopped = stopped or (allow is not None and not allow(step, sels[step]))
            if stopped:
                trajectory["steps"].append({"step": step, "tool": TOOL[step], "outcome": "refused", "error": OFF})
                continue
            trajectory["steps"].append(_step(row, result, step, snapshot, today, sel=sels[step], keys=keys, lock=lock,
                                             hist=hist, api=api, budget_day=token[:10],
                                             receipts=lambda name, text: _receipt(row, trajectory["id"], name, text)))
    finally:
        sr._release_call(token)
        trajectory["spent_usd"] = sum(s.get("usd") or 0.0 for s in trajectory["steps"])
        _keep(row, trajectory, lock)
    return trajectory


# ---------- the trajectory file ----------
def _path(key):
    return sr.DIR / "casos" / (sr.digest(key)[:32] + ".json")


def record(row, trajectory, lock):
    with lock:
        saved = state_file.read_for_write(_path(row["key"]), {})
        runs = (saved.get("runs") if saved.get("key") == row["key"] else None) or []
        kept = (runs + [trajectory])[-KEEP:]
        state_file.write(_path(row["key"]), json.dumps({"key": row["key"], "runs": kept}, ensure_ascii=False, indent=2))
        _prune_receipts(row["key"], {run["id"] for run in kept})


# ---------- the receipts: what each send carried, in a file of its own beside the trajectory ----------
def _receipts_dir(key):
    return sr.DIR / "casos" / (sr.digest(key)[:32] + ".recibos")


def _receipt(row, run_id, step, text):
    """Keep `text`, exactly what the step sends (Mis datos values already refused), for «Ver lo que recibió el
    modelo»; -> the receipt's name. The trajectory names it and never holds the text itself."""
    name = f"{run_id}-{step}.txt"
    state_file.write(_receipts_dir(row["key"]) / name, text)
    return name


def _prune_receipts(key, run_ids):
    folder = _receipts_dir(key)
    for path in folder.glob("*.txt") if folder.is_dir() else []:
        if path.name.split("-", 1)[0] not in run_ids:
            path.unlink(missing_ok=True)


def receipt(key, name):
    """The text a step sent, or None when the name is not one of this role's receipts."""
    if not re.fullmatch(r"[0-9a-f]{12}-(?:cv|nota|respuestas)\.txt", name or ""):
        return None
    try:
        return (_receipts_dir(key) / name).read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


def _keep(row, trajectory, lock):
    """record() at the end of a run: its drafts are already saved and its spend logged, so a trajectory file that
    cannot be read or written goes to the failures log and the run's results still reach the caller."""
    try:
        record(row, trajectory, lock)
    except OSError as exc:  # state_file.Unreadable included
        failures.record("worker case trajectory", exc)


def runs(key):
    """The role's recorded runs, oldest first; raises state_file.Unreadable when the file cannot be read."""
    saved = state_file.read(_path(key), {})
    return saved.get("runs") or [] if saved.get("key") == key else []
