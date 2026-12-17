"""Fit by role: which roles still need a reading, what a batch costs, and the approved background run.

«Revisar K vacantes» (Lo que busco) sends, per role, only what role_fit.request builds: the
posting and each passing profile's four lists. This module counts the roles that need a reading,
prices the batch from the person's real recent readings, and runs the approved batch in a
thread under its own spending cap (second_reader.RunCap), never past it and never against the
daily budget. The key is read by the Caller on its first ask, after the confirmation.
"""
import math
import os
import threading
import datetime as dt

try:
    import failures
    import pipeline_db
    import role_fit
    import second_reader
    import triage
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import failures, pipeline_db, role_fit, second_reader, triage

TYPICAL_TOKENS = (3800, 4900)  # input, output of one reading; measured on the person's own 2026-12 readings
RECENT, MIN_RECENT = 50, 10
CAP_MARGIN = 1.5  # the approved cap over the typical cost: real readings vary around their average


def candidates(profiles, role):
    """(label, prefs) of the profiles that can read this role: lists present, no failed filter."""
    out = []
    for name, prof in profiles:
        p = role_fit.prefs(prof)
        checks = triage.filters(prof, company=role["company"], title=role["title"],
                                location=role["location"], jd_text=role["jd"])
        if role_fit.ready(p) and not any(c["state"] == "fail" for c in checks):
            out.append((triage._label(name), p))
    return out


def _roles(lock):
    """Undecided roles with a description, as dicts; the database is read once, under the app lock."""
    with lock:
        con = pipeline_db.connect()
        try:
            rows = con.execute("SELECT key, slug, company, title, location FROM opportunities "
                               "WHERE (status IS NULL OR status='') ORDER BY rowid").fetchall()
        finally:
            con.close()
        fmap = pipeline_db.load_fmap() or {}
    out = []
    for key, slug, company, title, location in rows:
        folder = fmap.get(slug, "")
        path = os.path.join(triage.OPPS_DIR, folder, "JD.md") if folder else ""
        if path and os.path.isfile(path):
            out.append({"key": key, "company": company or "", "title": title or "",
                        "location": location or "", "jd": triage._read_text(path)})
    return out


def scan(profiles, lock):
    """{"passing", "current", "stale", "never", "roles"}: `roles` are those needing a reading, in
    database order; `stale` have readings made under other lists or another model, `never` none."""
    out = {"passing": 0, "current": 0, "stale": 0, "never": 0, "roles": []}
    for role in _roles(lock):
        cands = candidates(profiles, role)
        if not cands:
            continue
        reading = role_fit.read(role["key"], company=role["company"], title=role["title"],
                                location=role["location"], jd_text=role["jd"], candidates=cands)
        if reading["status"] == "too_long":
            continue
        out["passing"] += 1
        if reading["status"] == "ok":
            out["current"] += 1
        else:
            seen = bool(second_reader._entries(role["key"], "encaje"))
            out["stale" if seen else "never"] += 1
            out["roles"].append({**role, "candidates": cands})
    return out


def each_usd(selection):
    """US$ of one reading: the average of the last RECENT real ones (from MIN_RECENT), else typical tokens."""
    price = second_reader.PRICES.get(selection["model"])
    if price is None:
        return None
    used = [(int(e.get("input_tokens") or 0), int(e.get("output_tokens") or 0))
            for e in second_reader._usage_entries()
            if e.get("via") in ("encaje", "encaje_manual") and e.get("ok") and e.get("model") == selection["model"]]
    used = used[-RECENT:]
    tokens = (tuple(sum(t[i] for t in used) / len(used) for i in (0, 1)) if len(used) >= MIN_RECENT
              else TYPICAL_TOKENS)
    return (tokens[0] * price[0] + tokens[1] * price[1]) / 1e6


def _ceil_cents(usd):
    return math.ceil(round(usd * 100, 6)) / 100


def sent_text(role):
    """The exact user message a reading of this role sends, as role_fit.read builds it."""
    return role_fit.request(second_reader.vacancy(role["company"], role["title"], role["location"], role["jd"]),
                            role["candidates"])


def snapshot(found, selection):
    """What the review screen shows and the confirmation must still match, or None with nothing to read."""
    if not found["roles"]:
        return None
    each = each_usd(selection)
    first = found["roles"][0]
    text = sent_text(first)
    bound = second_reader.reservation_estimate(text, selection["model"], system=role_fit.SYSTEM, schema=role_fit.SCHEMA)
    if each is None or bound is None:
        return None
    typical = each * len(found["roles"])
    return {"count": len(found["roles"]), "first": first["key"], "text": text, "system": role_fit.SYSTEM,
            "typical": typical, "cap": _ceil_cents(max(typical * CAP_MARGIN, bound)),
            "provider": selection["provider"], "model": selection["model"]}


def matches(snap, found, selection):
    """True while the roles, their lists and the model are what the person reviewed."""
    return bool(found["roles"]) and (snap["provider"], snap["model"]) == (selection["provider"], selection["model"]) \
        and found["roles"][0]["key"] == snap["first"] and sent_text(found["roles"][0]) == snap["text"]


class Run:
    """One approved background run at a time; its status lives in memory for the pages."""

    def __init__(self):
        self.thread, self.halt = None, threading.Event()
        self.status = {"running": False, "done": 0, "total": 0, "spent": 0.0, "cap": 0.0, "finished": "",
                       "reason": "", "failed": 0}

    def start(self, roles, caller, cap):
        if self.thread and self.thread.is_alive():
            return False
        self.halt.clear()
        self.status = {"running": True, "done": 0, "total": len(roles), "spent": 0.0, "cap": cap.limit,
                       "finished": "", "reason": "", "failed": 0}
        self.thread = threading.Thread(target=self._run, args=(roles, caller, cap), daemon=True)
        self.thread.start()
        return True

    def stop(self):
        self.halt.set()

    def _run(self, roles, caller, cap):
        st = self.status
        try:
            for role in roles:
                if self.halt.is_set():
                    st["reason"] = "stopped"
                    break
                reading = role_fit.read(role["key"], company=role["company"], title=role["title"],
                                        location=role["location"], jd_text=role["jd"],
                                        candidates=role["candidates"], caller=caller)
                st["done"] += 1
                st["spent"] = cap.spent
                if reading["status"] == "pending":
                    st["failed"] += 1
                    if caller.budget_reason == "cap":
                        st["reason"] = "cap"
                    elif caller.key_state in ("missing", "error"):
                        st["reason"] = "key"
                    elif caller.budget_reason == "unpriced":
                        st["reason"] = "unpriced"
                    elif caller.consecutive_failed >= 2:
                        st["reason"] = "failed"
                    if st["reason"]:
                        break
        except Exception as error:  # the page must say it failed, never hang on "leyendo"
            failures.record("worker fit review", error)
            st["reason"] = f"error: {type(error).__name__}"
        finally:
            st["spent"] = cap.spent
            st["running"] = False
            st["finished"] = dt.datetime.now().strftime("%H:%M")
