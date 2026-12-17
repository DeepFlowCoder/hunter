"""Core of the app: pipeline reads, the score memo, dispositions, JD paste and capture.

Other modules reach it as `core.<name>` so a test patches one owner.
"""
import os
import re
import pickle
import contextlib
import json
import sqlite3
import datetime
from typing import Any

try:
    import discover
    import linkedin_connections
    import pipeline_db
    import second_reader
    import triage
    import workflow
    import outreach
    import capture
    import page_extract
    import quadrant
    from ui_base import DISPOSITIONS, SOURCE_ES
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import discover, linkedin_connections, pipeline_db, second_reader, triage, workflow, outreach, capture, page_extract, quadrant
    from tooling.ui_base import DISPOSITIONS, SOURCE_ES


def _now_iso():
    return datetime.datetime.now().isoformat(timespec="seconds")


def _today():
    return datetime.date.today().isoformat()


MIN_JD = 80              # characters: shorter pastes are almost certainly a mistake


OAUTH_TTL = 600          # seconds a Google sign-in may take


PAIR_TTL = 300           # seconds a phone-pairing link stays valid


ENTRY_TTL = 120          # seconds an entry link stays valid


def db_rows(sql, params=()) -> list[dict[str, Any]]:
    """Read-only query on the pipeline DB -> list of dicts ([] before the first run)."""
    if not os.path.isfile(pipeline_db.DB):
        return []
    con = sqlite3.connect(f"file:{pipeline_db.DB}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in con.execute(sql, params)]
    except sqlite3.OperationalError:
        return []  # a DB without the table yet
    finally:
        con.close()


def _folder(row, fmap):
    name = (fmap or {}).get(row.get("slug") or "", "")
    return os.path.join(discover.OPPS_DIR, name) if name else ""


def _linkedin_meta(folder):
    try:
        with open(os.path.join(folder, "linkedin.json"), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _sources():
    return {r["key"]: r for r in db_rows("SELECT key, source, board, external_id FROM discovered")}


def _captured_keys():
    return {r["key"] for r in db_rows("SELECT key FROM captured_roles")}


def _enrich(row, fmap, sources, captured=None):
    """`captured`: the captured_roles keys, read once per listing instead of once per row."""
    folder = _folder(row, fmap)
    jd_path = os.path.join(folder, "JD.md") if folder else ""
    li = _linkedin_meta(folder) if folder else {}
    src = (sources.get(row["key"]) or {}).get("source") or ""
    captured = row["key"] in (_captured_keys() if captured is None else captured)
    return {**row, "captured": captured, "folder": folder, "jd_path": jd_path if jd_path and os.path.isfile(jd_path) else "",
            "li": li, "source": src, "source_es": SOURCE_ES.get(src, "Manual" if not src else src)}


def _roles(rows, targets_path=None) -> list[dict[str, Any]]:
    """Pipeline rows with their folder, posting, source and the people you know at each company."""
    fmap, sources, captured = pipeline_db.load_fmap(), _sources(), _captured_keys()
    connections = linkedin_connections.load(targets_path=targets_path)
    return [{**_enrich(r, fmap, sources, captured),
             "contacts": connections.for_role(r.get("company"), r.get("title") or "")}
            for r in rows]


def undispositioned(targets_path=None) -> list[dict[str, Any]]:
    return _roles(db_rows("""SELECT * FROM opportunities WHERE (status IS NULL OR status='') ORDER BY rowid"""),
                  targets_path)


SCORE_MEMO_MAX = 4096  # entries; a full memo is simply cleared


def score_row(row, profiles, caller=None, memo=None, profiles_key=None, evaluation_key=None) -> tuple[str, dict[str, Any]]:
    """Rules plus the cached second reading; only with a caller may a reading be bought now.

    Without a caller the result is a pure function of the JD text, the row
    fields below, the profiles and the second reader's saved state for this
    role, so `memo` (a dict owned by the App) reuses it under a key made of
    exactly those inputs: a new JD, profile edit, model choice or fresh
    reading is a new key, never a stale hit. Each caller gets its own copy.
    `profiles_key` is second_reader.profiles_hash(profiles), when a listing
    already computed it once for all its rows; `evaluation_key` is
    triage.evaluation_key(profiles), computed the same way.
    """
    with open(row["jd_path"], encoding="utf-8", errors="replace") as f:
        jd = f.read()
    args: dict[str, Any] = dict(company=row.get("company") or "", title=row.get("title") or "",
                location=row.get("location") or "",
                warm=triage._detect_warm(row.get("notes_raw")) or bool(row.get("contacts")))
    if caller is not None or memo is None:
        return jd, triage.score_jd_multi(jd, **args, profiles=profiles, role_key=row.get("key"), caller=caller,
                                         evaluation_key=evaluation_key)
    key = (row.get("key"), jd, tuple(args.values()), profiles_key or second_reader.profiles_hash(profiles),
           second_reader.cache_state(row.get("key")))
    if key not in memo:
        if len(memo) >= SCORE_MEMO_MAX:
            memo.clear()
        memo[key] = pickle.dumps(triage.score_jd_multi(jd, **args, profiles=profiles, role_key=row.get("key"),
                                                       evaluation_key=evaluation_key))
    return jd, pickle.loads(memo[key])  # a fresh copy, far cheaper than deepcopy


def _listed(row, res) -> bool:
    """Decidir lists a role that passes the gate, and one you sent yourself whatever it scored."""
    return bool(row["captured"]) or res["recommendation"] in ("APPLY", "CONSIDER")


def scored_row(r, profiles, receipts, memo=None, profiles_key=None, evaluation_key=None) -> dict[str, Any]:
    """The role as Decidir draws it: score, referral state and salary ratio."""
    jd, res = score_row(r, profiles, memo=memo, profiles_key=profiles_key, evaluation_key=evaluation_key)
    prof = next((p for name, p in profiles if name == res.get("profile")), None)
    return {**r, "result": res, "ref_state": outreach.referral_state(receipts, r["key"]),
            "salary_ratio": quadrant.salary_ratio(jd, prof)}


def queue_row(r, profiles, receipts, memo=None, profiles_key=None, evaluation_key=None) -> dict[str, Any] | None:
    """The role as Decidir lists it, or None when it is not listed."""
    row = scored_row(r, profiles, receipts, memo, profiles_key, evaluation_key)
    return row if _listed(r, row["result"]) else None


def queues(profiles, targets_path=None, memo=None, rows=None) -> tuple[list[Any], list[Any]]:
    """(today: scored APPLY/CONSIDER rows best first, then your own that fail the gate; needs_jd: rows without a JD).

    `rows`: this request's undispositioned() snapshot, when it already has one.
    """
    today, needs = [], []
    receipts = outreach.records()
    profiles_key = second_reader.profiles_hash(profiles)
    evaluation_key = triage.evaluation_key(profiles)
    for r in undispositioned(targets_path) if rows is None else rows:
        if not r["jd_path"]:
            needs.append(r)
            continue
        listed = queue_row(r, profiles, receipts, memo, profiles_key, evaluation_key)
        if listed:
            today.append(listed)
    today.sort(key=lambda r: (-r["result"]["final_score"], r.get("company") or "", r.get("title") or ""))
    # The ones you sent always appear; those that fail the gate wait in their own group at the end.
    passing = [r for r in today if r["result"]["recommendation"] in ("APPLY", "CONSIDER")]
    return passing + [r for r in today if r not in passing], needs


def decided(profiles, targets_path=None, memo=None) -> list[dict[str, Any]]:
    """Every role you decided that has a posting, scored as Decidir scores the rest, whatever it scores now: Decidir's
    map keeps them in sight once they leave the list. A role the app closed before any decision of yours is left out
    (quadrant.decision)."""
    receipts = outreach.records()
    profiles_key = second_reader.profiles_hash(profiles)
    evaluation_key = triage.evaluation_key(profiles)
    rows = [r for r in db_rows("SELECT * FROM opportunities WHERE status IS NOT NULL AND status != '' ORDER BY rowid")
            if quadrant.decision(r["status"])]
    return [scored_row(r, profiles, receipts, memo, profiles_key, evaluation_key)
            for r in _roles(rows, targets_path) if r["jd_path"]]


def decide_count(profiles, rows, memo, seen) -> int:
    """How many roles Decidir lists, len(queues(...)[0]), for the frame that every screen of Proceso draws.

    Scoring keys its memo on bytes, so each view reads every posting and its readings again; for one number
    that made each screen of Proceso as slow as Decidir. `seen` (a dict the App owns) keeps each role's
    verdict under the same inputs taken by `second_reader.saved` instead of read, so a view scores only the
    roles whose inputs were saved again since the last one.
    """
    world = (second_reader.profiles_hash(profiles), second_reader.state_stamp())
    evaluation_key = triage.evaluation_key(profiles)
    verdicts = seen.get("verdicts", {}) if seen.get("world") == world else {}
    kept = {}
    for r in rows:
        if not r["jd_path"]:
            continue
        key = (r["key"], r["captured"], r.get("company"), r.get("title"), r.get("location"), r.get("notes_raw"),
               bool(r.get("contacts")), r["jd_path"], second_reader.saved(r["jd_path"]))
        if key not in verdicts:
            verdicts[key] = _listed(r, score_row(r, profiles, memo=memo, profiles_key=world[0],
                                                    evaluation_key=evaluation_key)[1])
        kept[key] = verdicts[key]
    seen.update(world=world, verdicts=kept)
    return sum(kept.values())


def in_progress() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(rows, live): every role with a stage or a message of yours, and those among them still moving.
    `live` adds to the staged roles those that only have a message; its one reader is `en_marcha_count`,
    which keeps the staged ones."""
    tracked = {x["key"] for x in outreach.records()}
    rows = [r for r in db_rows("SELECT * FROM opportunities") if r.get("status") or r["key"] in tracked]
    return rows, [r for r in rows if (r.get("status") or "") in workflow.STAGES or not r.get("status")]


def en_marcha_count() -> int:
    """The number the frame draws beside «En marcha»: roles at a stage, the one definition for the page and the deck's answer."""
    return sum((r.get("status") or "") in workflow.STAGES for r in in_progress()[1])


def find_row(key, targets_path=None) -> dict[str, Any] | None:
    rows = db_rows("SELECT * FROM opportunities WHERE key=?", (key,))
    if not rows:
        return None
    row = _enrich(rows[0], pipeline_db.load_fmap(), _sources())
    row["contacts"] = linkedin_connections.load(targets_path=targets_path).for_role(
        row.get("company"), row.get("title") or "")
    return row


def decision_log(folder) -> list[Any]:
    try:
        with open(os.path.join(folder, "README.md"), encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return []
    m = re.search(r"^## Decision log.*?$(.*?)(?=^## |\Z)", text, re.M | re.S)
    return [ln[2:].strip() for ln in (m.group(1) if m else "").splitlines() if ln.startswith("- ")]


def append_decision(folder, line) -> None:
    """Append one line to the folder README's decision log (append-only by convention)."""
    discover.append_decision(folder, line)


# ---------- writing (always under the app lock) ----------
def set_disposition(row, code, today=None, reason="", referral_reason="", return_on="") -> str:
    status, label = DISPOSITIONS[code]
    if row.get("status"):
        raise ValueError("Esta vacante ya tiene una decisión; recarga la página.")
    try:
        workflow.decide(row["key"], status, today or _today(), reason, referral_reason, return_on)
    except SystemExit as e:
        raise ValueError(str(e)) from e
    if row.get("folder"):
        append_decision(row["folder"], f"{today or _today()} — {status} — decidido en la app")
    return label


def _role_for(row, description):
    src = (_sources().get(row["key"]) or {})
    li = row.get("li") or {}
    meta = {"linkedin": li} if li else {}
    return discover.Role(src.get("source") or "manual", row.get("company") or "", src.get("board") or "app",
                         src.get("external_id") or pipeline_db.slugkey(row.get("company"), row.get("title")),
                         row.get("title") or "", location=row.get("location") or "",
                         workplace=row.get("type") or "", url=row.get("url") or "",
                         description=description, meta=meta)


def paste_jd(row, text, profiles, today=None, *, lock=None, read=True) -> dict[str, Any]:
    """Write the pasted description as JD.md, score it and record the score. -> result.

    `read=False`: rules only; the caller launches the model's reading itself (llm_jobs.read_role)."""
    lock = lock if lock is not None else contextlib.nullcontext()
    with lock:
        res = _paste_jd_rules(row, text, profiles, today)
    if read:
        return _read_captured(row["key"], profiles, lock=lock) or res
    return res


def _paste_jd_rules(row, text, profiles, today=None):
    text = (text or "").strip()
    if len(text) < MIN_JD:
        raise ValueError(f"la descripción es muy corta ({len(text)} caracteres): pega el texto completo")
    today = today or _today()
    role = _role_for(row, text)
    folder = row.get("folder")
    if not folder:
        fmap = pipeline_db.load_fmap()
        name = discover.folder_name(role, set(fmap.values()))
        folder = os.path.join(discover.OPPS_DIR, name)
        discover._write_atomic(os.path.join(folder, "README.md"), discover.render_readme(role, today))
        fmap[row["slug"]] = name
        discover._write_atomic(pipeline_db.FMAP_PATH,
                               json.dumps(fmap, ensure_ascii=False, indent=2, sort_keys=True))
    discover._write_atomic(os.path.join(folder, "JD.md"), discover.render_jd(role, today))
    row = {**row, "folder": folder, "jd_path": os.path.join(folder, "JD.md")}
    _, res = score_row(row, profiles)
    record_score(row, res)
    append_decision(folder, f"{today} — JD pegada en la app — {round(res['final_score'])} "
                            f"{res['recommendation']}")
    return res


def record_score(row, res) -> None:
    con = pipeline_db.connect()
    triage._insert_score(con, res, row.get("url"), row.get("company"), row.get("title"))
    if not (row.get("rec") or "").lower().endswith(("overridden", "overridden)")):
        con.execute("UPDATE opportunities SET rec=?, score=?, lane=?, updated_at=?, "
                    "cv_variant=CASE WHEN cv_variant_manual=1 THEN cv_variant ELSE ? END WHERE key=?",
                    (res["recommendation"], int(round(res["final_score"])), res["lane"],
                     datetime.datetime.now().isoformat(timespec="seconds"), res["cv_variant"], row["key"]))
    pipeline_db.commit_back(con)


def capture_one(form, profiles, *, targets_path, http, lock, today=None, read=True, notes=None) -> Any:
    """Save the sent role with its rules score. `read=False` leaves the model's reading to the caller;
    otherwise it is read here, which suits a caller that already runs in the background.
    `notes` collects what reading the link found. The model extracts a page without structured data
    here, outside the lock, as the reading does."""
    today = today or _today()
    extract = None
    if second_reader.enabled():
        extract = lambda html: page_extract.read(html, second_reader.Caller(lock=lock))  # noqa: E731
    role, route = capture.resolve(form.get("texto", ""), title=form.get("title", ""),
                                  company=form.get("company", ""), location=form.get("location", ""),
                                  description=form.get("jd", ""), targets_path=targets_path, http=http,
                                  extract=extract, notes=notes)
    key = capture.save(role, route, today, targets_path=targets_path, http=http, lock=lock)
    with lock:
        row = find_row(key, targets_path)
        if row is None:  # the board lookup ran with the lock free, when an import of Tus datos can swap the database
            raise ValueError("La vacante cambió mientras buscaba su descripción; mándala otra vez.")
        if not row["jd_path"] and role.description:
            paste_jd(row, role.description, profiles, today, read=False)
        elif row["jd_path"]:
            _, result = score_row(row, profiles)
            record_score(row, result)
    if read:
        _read_captured(key, profiles, lock=lock, targets_path=targets_path)
    return key


def _read_captured(key, profiles, *, lock, targets_path=None, caller=None):
    """Rules are already saved. The model is asked with the provider's normal timeout, outside the lock."""
    with lock:
        row = find_row(key, targets_path)
        if not row or not row["jd_path"]:
            return None
        jd, _ = score_row(row, profiles)
    triage.score_jd_multi(jd, company=row.get("company") or "", title=row.get("title") or "",
                          location=row.get("location") or "", profiles=profiles, role_key=key,
                          warm=triage._detect_warm(row.get("notes_raw")) or bool(row.get("contacts")),
                          caller=caller or second_reader.Caller(lock=lock))
    with lock:
        current = find_row(key, targets_path)
        if not current or not current["jd_path"] or current.get("status"):
            return None
        # Re-read current inputs and cache: preserve concurrent edits and decisions.
        _, result = score_row(current, profiles)
        record_score(current, result)
        return result
