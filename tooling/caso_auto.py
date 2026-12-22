"""When Hunter prepares a role's case on its own: the trigger rules, the person's one-time activation and the worker.

Two modes, chosen once on the activation screen (caso_ui) and only ever one of them:

- `antes`: after each search, every role that is not decided yet and scores at or above its winning profile's
  apply threshold (the verdict APPLY, the gate Decidir itself uses) gets its case prepared in the background, best
  score first, up to the person's daily cap (default 5). A role already decided, sent or closed never runs, a
  below-threshold role never runs (a confirmed referral only changes what Postular accepts, not this), and a role
  whose case Hunter already tried to prepare is not tried again by itself: the person repeats a failed step from
  its own reviewed screen.
- `al_postular`: right after a Postular (decision.decide, a confirmed-referral Postular included) the role runs,
  with no review step before the send: the activation is that review.

Both run tooling/caso.py, the same harness Por enviar's batch uses, so the steps, gates, budget reservation and
trajectory are one engine. Nothing runs without an activation that still matches the models the person chose: the
activation records which provider and model serves each step, and choosing another in Ajustes voids it. Nothing
is sent to anyone, approved or submitted: the drafts stay drafts until the person approves each one.
"""
import threading

try:
    import app_core as core
    import caso
    import failures
    import second_reader as sr
    import state_file
    import triage
except ImportError:
    from tooling import app_core as core, caso, failures, second_reader as sr, state_file, triage

MODES = ("antes", "al_postular")
AUTO = ("antes", "al_postular")  # the triggers a trajectory can name that were not the person's own batch
DEFAULT_CAP = 5
MAX_CAP = 30  # keeps one search from spending the whole budget on roles the person has not looked at
STATE = "caso_listo"
LEDGER = "caso_listo_hoy"


# ---------- the person's activation ----------
def signature():
    """Who serves each step now, as the activation names them."""
    return {step: f"{sel['provider']}/{sel['model']}" for step in caso.STEPS
            for sel in (sr.selection(caso.USE[step]),)}


def config():
    """The saved activation or None; an unreadable state file shows none."""
    saved = sr._shown_state().get(STATE)
    return saved if isinstance(saved, dict) and saved.get("modo") in MODES else None


def active():
    """The activation while it still matches the models chosen for each step, else None."""
    saved = config()
    return saved if saved and saved.get("firma") == signature() else None


def cap_of(value):
    try:
        cap = int(str(value).strip())
    except ValueError:
        raise ValueError("El tope diario es un número entero.") from None
    if not 1 <= cap <= MAX_CAP:
        raise ValueError(f"El tope diario va de 1 a {MAX_CAP} vacantes.")
    return cap


def activate(mode, cap, today):
    if mode not in MODES:
        raise ValueError("Elige cuándo preparar el caso.")
    sr._save_state(**{STATE: {"modo": mode, "tope": cap_of(cap), "desde": today, "firma": signature()}})


def set_cap(cap):
    saved = config()
    if not saved:
        raise ValueError("Primero activa el caso listo.")
    sr._save_state(**{STATE: {**saved, "tope": cap_of(cap)}})


def switch_off():
    sr._save_state(**{STATE: None})


# ---------- the trigger rules ----------
def done_today(today):
    saved = sr._shown_state().get(LEDGER) or {}
    return list(saved.get("claves") or []) if saved.get("dia") == today else []


def count_today(key, today):
    sr._save_state(**{LEDGER: {"dia": today, "claves": [*done_today(today), key]}})


def tried(key):
    """True when an automatic run already looked at this role. An unreadable record counts as tried: nothing is
    spent again on a role whose history cannot be read."""
    try:
        return any(run.get("trigger") in AUTO for run in caso.runs(key))
    except state_file.Unreadable:
        return True


def choose(scored, cap, counted=(), already=tried):
    """The roles `antes` prepares now, best score first. `scored` is [(row, result)] of the roles Decidir could list;
    `counted` the roles already prepared today by this rule, which use up the cap."""
    room = max(0, cap - len(counted))
    eligible = [(row, res) for row, res in scored
                if not row.get("status") and row.get("jd_path") and res.get("recommendation") == "APPLY"
                and row["key"] not in counted and caso.needed(row) and not already(row["key"])]
    eligible.sort(key=lambda x: (-x[1]["final_score"], x[0].get("company") or "", x[0].get("title") or ""))
    return [row for row, _ in eligible[:room]]


# ---------- the worker ----------
class Runner:
    """One background worker for the app. `api` is the transport seam tests replace; `keychain` the key's reader."""

    def __init__(self, app, api=None, keychain=None):
        self.app, self.api, self.keychain = app, api, keychain
        self.thread, self._jobs, self._mutex = None, [], threading.Lock()
        self.last = {"trigger": "", "keys": [], "stopped": ""}

    # the doors
    def after_search(self):
        return self._submit("antes", "")

    def after_postular(self, key):
        return self._submit("al_postular", key)

    def _submit(self, mode, key):
        saved = active()
        if not saved or saved["modo"] != mode:
            return False
        with self._mutex:
            self._jobs.append((mode, key))
            if not (self.thread and self.thread.is_alive()):
                self.thread = threading.Thread(target=self._work, daemon=True)
                self.thread.start()
        return True

    def wait(self):
        while True:
            with self._mutex:
                thread = self.thread
            if thread is None or not thread.is_alive():
                return
            thread.join()

    def _work(self):
        while True:
            with self._mutex:
                if not self._jobs:
                    return
                mode, key = self._jobs.pop(0)
            try:
                (self.run_antes if mode == "antes" else self.run_one)(*((key,) if key else ()))
            except Exception as exc:  # the worker must outlive one role's failure
                failures.record("worker case ready", exc)

    # the rules, run
    def run_antes(self, today=None):
        today = today or core._today()
        saved = active()
        if not saved or saved["modo"] != "antes":
            return []
        profiles = triage.load_profiles()
        with self.app.lock:
            scored = []
            for row in core.undispositioned(self.app.targets_path):
                if row.get("jd_path"):
                    try:
                        scored.append((row, core.score_row(row, profiles)[1]))
                    except (OSError, ValueError, KeyError):
                        continue  # an unreadable posting is not a role to prepare
            chosen = choose(scored, saved["tope"], done_today(today))
        keys, ran = caso.Keys(self.keychain), []
        self.last = {"trigger": "antes", "keys": ran, "stopped": ""}
        try:
            for row in chosen:
                if not active():  # switched off or re-modelled while the batch ran
                    self.last["stopped"] = "off"
                    break
                outcome = self._prepare(row["key"], "antes", keys, today, profiles)
                if outcome == "budget":
                    self.last["stopped"] = "budget"
                    break
                if outcome == "ran":
                    ran.append(row["key"])
        finally:
            keys.forget()
        return ran

    def run_one(self, key, today=None):
        today = today or core._today()
        saved = active()
        if not saved or saved["modo"] != "al_postular":
            return None
        keys = caso.Keys(self.keychain)
        try:
            return self._prepare(key, "al_postular", keys, today, triage.load_profiles())
        finally:
            keys.forget()

    def _prepare(self, key, trigger, keys, today, profiles):
        """-> "ran", "budget" (the daily budget cannot hold it: the caller stops), or why the role was left alone."""
        with self.app.lock:
            row = core.find_row(key, self.app.targets_path)
            if row is None or not row.get("jd_path"):
                return "gone"
            if trigger == "antes" and row.get("status"):
                return "decided"  # the person decided it since the list was read
            try:
                result = core.score_row(row, profiles)[1]
                if trigger == "antes" and result["recommendation"] != "APPLY":
                    return "below"
                steps = caso.needed(row)
                if not steps:
                    return "done"
                plan = caso.plan(row, result, steps)
            except (OSError, ValueError, KeyError) as exc:
                failures.record("worker case ready", exc)
                return "error"
        trajectory = caso.run(row, result, plan, today, keys=keys, lock=self.app.lock, trigger=trigger, api=self.api)
        steps = [s for s in trajectory["steps"] if s["step"] in caso.STEPS]
        if steps and all(s["outcome"] == "budget" for s in steps):
            return "budget"
        if trigger == "antes":
            with self.app.lock:
                count_today(key, today)
        return "ran"
