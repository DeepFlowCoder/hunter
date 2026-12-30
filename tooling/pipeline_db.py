#!/usr/bin/env python3
"""
pipeline_db.py — job-search pipeline, DB-primary (source of truth = data/pipeline.sqlite)

As of 2026-06-12 the SQLite database is the write surface. The Excel tracker
(Job_Pipeline_Tracker.xlsx) is now a DERIVED, read-only human view regenerated from
the DB on every `export`. Do NOT hand-edit the xlsx; if you must, run `import-xlsx`
to pull those edits back into the DB (escape hatch for the transition).

Why a DB primary with copy-through-tmp: every operation copies the DB to a native
temp file, works there, and copies the finished file back, so the live file is
never left half-written (and it works on filesystems that can't host a live SQLite).

Tables:
  opportunities   one row per posting (rowid preserves discovery order)
  status_history  appends a dated row only when an opportunity's status changes
  scores          per-dimension rubric fractions, joinable to opportunities by URL
  runs            one row per write/export operation
  discovered      one row per posting ingested by tooling/discover.py, keyed by
                  (source, board, external_id) so the same ATS posting is never re-added
  posting_checks  the newest reading of whether each role's own site still publishes it (tooling/expiry.py)

CLI:
  python3 -m tooling.pipeline_db export                  # DB -> xlsx view + pipeline_data.js
  python3 -m tooling.pipeline_db import-xlsx [path]      # xlsx -> DB (seed / reconcile manual edits)
  python3 -m tooling.pipeline_db append --json ROW.json  # add a discovered posting (or a JSON list)
  python3 -m tooling.pipeline_db set-status --url URL --status S [--note N] [--date YYYY-MM-DD]
  python3 -m tooling.pipeline_db query "SELECT ... "     # ad-hoc read-only SQL

Persistence heartbeat:
  python3 -m tooling.pipeline_db dump                    # DB -> pipeline.sql (canonical text backup)
  python3 -m tooling.pipeline_db commit [--message M]    # stage content allowlist + commit if delta
  python3 -m tooling.pipeline_db snapshot [--push]       # off-disk: push to remote (+ optional local snapshot dir)
  python3 -m tooling.pipeline_db stamp --task ID         # self-stamp last_run in jh_tasks.json
  python3 -m tooling.pipeline_db persist [--message M] [--push]  # dump + commit + optional push

Disposition loop (pull-based WIP limits):
  python3 -m tooling.pipeline_db dispose [--floor 50]    # auto-Skip undispositioned APPLY/CONSIDER below floor (conservative guard)
  python3 -m tooling.pipeline_db batch [--n 10]          # surface top-N undispositioned for today's decision queue
  python3 -m tooling.pipeline_db hold-expire [--days 28] # auto-Skip Hold rows older than N days (no silent slow-Skip)
"""
import os, re, io, json, sqlite3, datetime, sys, shutil, tempfile, argparse, weakref
from typing import Any
from tooling import state_file
from tooling.process_lock import ProcessLock
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEFAULT_DB = os.path.join(ROOT, "data", "pipeline.sqlite")
DB   = os.environ.get("PIPELINE_DB") or DEFAULT_DB
XLSX = os.environ.get("PIPELINE_XLSX") or os.path.join(ROOT, "data", "pipeline.xlsx")
JS   = os.environ.get("PIPELINE_JS") or os.path.join(ROOT, "data", "pipeline_data.js")
# Only the naming prefix and folder of each connection's own work file; tests redirect it.
WORK = os.path.join(tempfile.gettempdir(), "pipeline_work.db")
FMAP_PATH = os.environ.get("PIPELINE_FMAP") or os.path.join(ROOT, "data", "opp_folder_map.json")
# Persistence-heartbeat paths + policy
SQL_DUMP = os.environ.get("PIPELINE_SQL") or os.path.join(ROOT, "data", "pipeline.sql")
JH_TASKS = os.environ.get("PIPELINE_JH_TASKS") or os.path.join(ROOT, "data", "jh_tasks.json")
# Content paths the heartbeat is allowed to stage. A scoped add of the content dirs
# keeps the binary DB and generated views out of version control. Never `git add -A`.
# Tune this list to your own repo layout.
COMMIT_ALLOWLIST = ["data", "Opportunities", "docs", "templates", "README.md", ".gitignore"]
COLS = ["Score","Rec","Title","Company","Location","Type","URL","Strengths","Gaps","Status","Notes","Date","Lane"]
STATUS_FILL = {"Applied":"BBDEFB","Phone Screen":"FFE0B2","Technical":"FFCCBC","Onsite":"FFAB91",
               "Offer":"A5D6A7","Rejected":"EF9A9A","Ghosted":"E0E0E0"}
ACTIVE = {"To Apply","Applied","Ready to Apply","Phone Screen","Technical","Onsite","Submitted","Staged","Offer",
          "Re-engagement — awaiting recruiter ping"}
DEAD   = {"Skipped","Rejected","Ghosted","Expired","Withdrawn"}
PARKED = {"Hold"}   # "interesting but not convinced" — decided, not pursued yet

# ---------- helpers ----------
def slugkey(company, title) -> str:
    return re.sub(r"[^a-z0-9]+","-",f"{company}-{title}".lower()).strip("-")[:80]
def norm_date(v) -> str:
    if v is None: return ""
    if hasattr(v,"strftime"): return v.strftime("%Y-%m-%d")
    m=re.search(r"(\d{4}-\d{2}-\d{2})",str(v)); return m.group(1) if m else str(v)[:10]
def to_int(v) -> int | None:
    try: return int(float(v))
    except (TypeError,ValueError): return None
def outcome(s) -> str:
    return "active" if s in ACTIVE else "dead" if s in DEAD else "hold" if s in PARKED else "undispositioned"

# CV variant archetypes (strategic positioning, not title). Best-effort auto-tag at discovery;
# Real CV files are private: data/cv-variants/<variant>.pdf (or .docx/.md).
CV_VARIANTS = ["Process-Improvement","AI-Builder","AI-Change","Data-GTM","Program-Regulated"]
LANE_VARIANTS = {"ai-deployment": "AI-Builder", "ai-transformation": "AI-Change",
                 "ai-adjacent": "AI-Change", "strategy-ops": "Data-GTM", "marketplace-ops": "Data-GTM",
                 "process-improvement": "Process-Improvement", "program-regulated": "Program-Regulated"}
def classify_variant(title, lane="", strengths="", gaps="", profile=None) -> str:
    scored = profile is not None
    profile = profile or {}
    explicit = (profile.get("cv_variants") or {}).get(lane) or profile.get("cv_variant")
    if explicit:
        if explicit not in CV_VARIANTS:
            raise ValueError("Unknown CV variant in profile; see docs/cv-variants.md")
        return explicit
    if lane in LANE_VARIANTS:
        return LANE_VARIANTS[lane]
    if profile.get("name") == "ai-fde":
        return "AI-Builder"
    if scored:
        return "Data-GTM"  # explicit default for an unmapped profile, never inferred from its title
    t = (title or "").lower()
    if re.search(r"\bai\b|enablement|adoption|transformaci|transformation|innovaci|innovation|digital|change management", t):
        return "AI-Change"
    if re.search(r"continuous improvement|operational excellence|process excellence|process and operations|mejora continua|excelencia operativa|\blean\b|six sigma|kaizen", t):
        return "Process-Improvement"
    if re.search(r"program manager|project manager|project lead|programme|\bpmo\b|lifecycle|\bbpa\b|business planning", t):
        return "Program-Regulated"
    if re.search(r"business intelligence|\bbi\b|analytics|\bdata\b|forecast", t):
        return "Data-GTM"
    return "Data-GTM"  # S&O / GTM / strategy catch-all folds into Data-GTM
# Higher rank = keep when two rows share a URL (most-progressed wins).
_RANK=["Offer","Onsite","Technical","Phone Screen","Submitted","Applied","Re-engagement — awaiting recruiter ping",
       "Staged","Ready to Apply","To Apply","Hold","Live","Drafted","New","Withdrawn","Rejected","Ghosted","Expired","Skipped"]
def status_rank(s) -> int:
    s=(s or "").strip()
    return (len(_RANK)-_RANK.index(s)) if s in _RANK else 0
def parse_notes(notes) -> dict[str, str]:
    out={"verification":"","cv_path":"","folder_path":"","jd_path":"","comp_stated":""}
    if not notes: return out
    for seg in [s.strip() for s in str(notes).split("|") if s.strip()]:
        low=seg.lower()
        if low.startswith("liveness") or "verified live" in low or seg.startswith("EXPIRED"): out["verification"]=seg
        elif low.startswith("cv ") or "/cvs/tailored/" in low:
            m=re.search(r"(~?/[^\s|]+)",seg); out["cv_path"]=m.group(1) if m else seg
        elif "folder: opportunities/" in low or low.startswith("packet:"):
            m=re.search(r"(Opportunities/[^\s|]+)",seg); out["folder_path"]=m.group(1) if m else seg
        elif low.startswith("jd:"): out["jd_path"]=seg.split(":",1)[1].strip()
        elif "comp" in low or re.search(r"\$\s?\d",seg) or "usd" in low or "mxn" in low:
            if not out["comp_stated"]: out["comp_stated"]=seg
    return out

# ---------- connection (copy-through-tmp) ----------
class _WorkConnection(sqlite3.Connection):
    """A connection to its own private copy of the pipeline, removed on close or collection."""
    work_path = ""
    _cleanup: weakref.finalize | None = None
    def close(self) -> None:
        try: super().close()
        finally:
            if self._cleanup is not None:
                self._cleanup()
            else:
                _remove_work(self.work_path)

def _remove_work(path: str) -> None:
    for p in (path, path + "-journal"):
        try: os.remove(p)
        except FileNotFoundError: pass

def _new_work_file() -> str:
    stem, ext = os.path.splitext(os.path.basename(WORK))
    fd, path = tempfile.mkstemp(prefix=stem + "-", suffix=ext, dir=os.path.dirname(WORK))
    os.close(fd)
    return path

def lock() -> ProcessLock:
    """The one lock every writer of this database shares: the app and each step of the daily run, each in its own
    process. Saves copy a whole file back, so two writers without it can lose a save or interleave one."""
    return ProcessLock(DB + ".app.lock")

def connect(seed_if_missing=True) -> sqlite3.Connection:
    # A fresh work file per connection: two Hunters, scripts or tests sharing one temp
    # folder (the lock is per database, the temp folder is not) never overwrite each other.
    # Under pytest, a scratch DB redirected through PIPELINE_DB is allowed: a test
    # helper (measure_ux) imports pytest after the redirect, and only the person's
    # real default database is refused.
    if "pytest" in sys.modules and os.path.realpath(DB) == os.path.realpath(os.path.join(ROOT, "data", "pipeline.sqlite")):
        raise RuntimeError("pipeline_db.connect() refuses the real default database under pytest; point DB at a scratch file")
    path = _new_work_file()
    con = None
    try:
        if os.path.exists(DB):
            shutil.copyfile(DB, path)
        con = sqlite3.connect(path, factory=_WorkConnection)
        con.work_path = path
        # sqlite3's C dealloc never calls a Python close(), so an exception that drops a
        # connection must still remove its private copy; close() and commit_back fire this too.
        con._cleanup = weakref.finalize(con, _remove_work, path)
        ensure_schema(con)
    except BaseException:
        if con is not None:
            con.close()
        else:
            _remove_work(path)
        raise
    return con
BACKUP_KEEP = 14
BACKUP_DIR = os.environ.get("PIPELINE_BACKUP_DIR") or os.path.join(os.path.dirname(DB), "respaldos")
def _backup_failed(exc):
    # A backup problem must never block the save, but it must not be silent either.
    print(f"respaldo: no se pudo respaldar la base ({exc})", file=sys.stderr)
def backup_daily(today=None) -> str | None:
    """Keep one local copy per day of the DB as it stood BEFORE that day's first save,
    so a bad save is recoverable. sqlite's online backup reads a consistent snapshot and
    refuses an unreadable file; the copy is written aside and renamed into place."""
    if not os.path.exists(DB): return None
    day=(today or datetime.date.today()).isoformat()
    dst=os.path.join(BACKUP_DIR,f"pipeline_{day}.sqlite")
    if os.path.exists(dst): return None
    tmp=dst+".tmp"
    try:
        os.makedirs(BACKUP_DIR,exist_ok=True)
        src=sqlite3.connect(f"file:{DB}?mode=ro",uri=True); out=sqlite3.connect(tmp)
        try: src.backup(out)
        finally: out.close(); src.close()
        os.replace(tmp,dst)
        for old in sorted(f for f in os.listdir(BACKUP_DIR)
                          if f.startswith("pipeline_") and f.endswith(".sqlite"))[:-BACKUP_KEEP]:
            os.remove(os.path.join(BACKUP_DIR,old))
        return dst
    except (OSError,sqlite3.Error) as e:
        if os.path.exists(tmp): os.remove(tmp)
        _backup_failed(e)
        return None
def commit_back(con) -> None:
    path = con.work_path
    try:
        con.commit()
        # Close without deleting yet: the copy below still reads the work file.
        sqlite3.Connection.close(con)
        backup_daily()
        # Copy beside DB and rename: os.replace is atomic on one volume, so a save that
        # fails halfway (disk full) leaves the previous DB intact instead of a truncated one.
        tmp=DB+".saving"
        try:
            with open(path,"rb") as s, open(tmp,"wb") as d:
                shutil.copyfileobj(s,d); d.flush(); os.fsync(d.fileno())
            os.replace(tmp,DB)
        except BaseException:
            if os.path.exists(tmp): os.remove(tmp)
            raise
    finally:
        cleanup = getattr(con, "_cleanup", None)
        if cleanup is not None:
            cleanup()
        else:
            _remove_work(path)
def ensure_schema(con) -> None:
    con.executescript("""
    CREATE TABLE IF NOT EXISTS opportunities(
      key TEXT PRIMARY KEY, slug TEXT, company TEXT, title TEXT, role_slug TEXT, location TEXT,
      type TEXT, url TEXT, lane TEXT, rec TEXT, score INTEGER, status TEXT, outcome TEXT,
      strengths TEXT, gaps TEXT, comp_stated TEXT, verification TEXT,
      cv_path TEXT, folder_path TEXT, jd_path TEXT, has_opp_folder INTEGER,
      opp_folder TEXT, cv_file TEXT, has_jd INTEGER, cl_file TEXT, prep_count INTEGER,
      date_added TEXT, notes_raw TEXT, updated_at TEXT, cv_variant TEXT);
    CREATE TABLE IF NOT EXISTS status_history(
      id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT, company TEXT, title TEXT,
      status TEXT, score INTEGER, snapshot_date TEXT, run_id INTEGER);
    CREATE TABLE IF NOT EXISTS scores(
      url TEXT PRIMARY KEY, company TEXT, role TEXT, lane TEXT, rec TEXT, status TEXT,
      orig_score INTEGER, f_title REAL, f_seniority REAL, f_geography REAL,
      f_comp REAL, f_skills REAL, f_sector REAL);
    CREATE TABLE IF NOT EXISTS runs(
      run_id INTEGER PRIMARY KEY AUTOINCREMENT, run_at TEXT, op TEXT,
      total INTEGER, active INTEGER, dead INTEGER, new_transitions INTEGER);
    CREATE TABLE IF NOT EXISTS discovered(
      source TEXT, board TEXT, external_id TEXT, key TEXT, company TEXT, title TEXT,
      url TEXT, posted_at TEXT, first_seen TEXT,
      PRIMARY KEY(source, board, external_id));
    CREATE INDEX IF NOT EXISTS ix_hist_key ON status_history(key);
    CREATE INDEX IF NOT EXISTS ix_opp_url ON opportunities(url);
    CREATE TABLE IF NOT EXISTS captured_roles(
      key TEXT PRIMARY KEY, captured_on TEXT NOT NULL, route TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS captured_mail(
      account TEXT, message_id TEXT, PRIMARY KEY(account,message_id));
    CREATE TABLE IF NOT EXISTS app_decisions(
      id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT, day TEXT, choice TEXT, reason TEXT, against TEXT);
    CREATE TABLE IF NOT EXISTS outreach(
      key TEXT, kind TEXT, stage TEXT, since TEXT, state TEXT, sent_on TEXT, confirmed_on TEXT,
      PRIMARY KEY(key,kind,stage,since));
    CREATE TABLE IF NOT EXISTS outreach_contacts(
      key TEXT, fp TEXT, sent_on TEXT, PRIMARY KEY(key,fp));
    CREATE TABLE IF NOT EXISTS interview_debriefs(
      id INTEGER PRIMARY KEY AUTOINCREMENT, key TEXT, stage TEXT, since TEXT, saved_on TEXT,
      mood TEXT, question TEXT, weakness TEXT, next_step TEXT, due_on TEXT,
      UNIQUE(key,stage,since));
    CREATE TABLE IF NOT EXISTS posting_checks(
      key TEXT PRIMARY KEY, checked_on TEXT, state TEXT, detail TEXT, until TEXT);
    """)
    # migrate older DBs that predate the cv_variant column
    try: con.execute("ALTER TABLE opportunities ADD COLUMN cv_variant TEXT")
    except Exception: pass
    # v2 Phase 3 (disposition loop): triage columns managed ONLY by dispose/batch/hold-expire/set-status,
    # never by the discovery upsert (which is why the INSERT above names its columns explicitly).
    for _col in ("surfaced_at", "hold_since"):
        try: con.execute(f"ALTER TABLE opportunities ADD COLUMN {_col} TEXT")
        except Exception: pass
    for _definition in ("cv_variant_manual INTEGER DEFAULT 0", "application_path TEXT"):
        try: con.execute(f"ALTER TABLE opportunities ADD COLUMN {_definition}")
        except sqlite3.OperationalError: pass
    try: con.execute("ALTER TABLE status_history ADD COLUMN due_on TEXT")
    except sqlite3.OperationalError: pass
    # Referral map (decision 5): one-way fingerprint of the person asked, never a name.
    try: con.execute("ALTER TABLE outreach ADD COLUMN contact_fp TEXT")
    except sqlite3.OperationalError: pass
    # The verdict a Postular went against on purpose (SKIP or CONSIDER), empty when the gate let it through.
    try: con.execute("ALTER TABLE app_decisions ADD COLUMN against TEXT")
    except sqlite3.OperationalError: pass

def load_fmap() -> dict[str, Any]:
    """slug -> role folder. Read strictly, writers included: a damaged map raises `state_file.Unreadable` and stays
    in place, because a fresh empty map would detach every role from its folder."""
    return state_file.read(FMAP_PATH, {})
def inventory(folder) -> dict[str, Any]:
    import glob
    base=os.path.join(ROOT,"Opportunities",folder)
    if not folder or not os.path.isdir(base):
        return {"opp_folder":"","cv_file":"","has_jd":0,"cl_file":"","prep_count":0,"has_opp_folder":0}
    cvs=sorted(os.path.basename(x) for x in glob.glob(os.path.join(base,"CV","*.docx")))
    cl=[os.path.basename(x) for x in glob.glob(os.path.join(base,"*")) if "CoverLetter" in os.path.basename(x) or "Cover_Letter" in os.path.basename(x)]
    return {"opp_folder":folder,"cv_file":cvs[0] if cvs else "","has_jd":1 if os.path.exists(os.path.join(base,"JD.md")) else 0,
            "cl_file":cl[0] if cl else "","prep_count":len(glob.glob(os.path.join(base,"Prep","*"))),"has_opp_folder":1}

def _record(row, fmap, seq=0):
    """row: dict with the 13 column names. -> normalized opportunities dict.
    Identity (key) = URL when present (the schema dedupe key), else slug+seq so no row is lost."""
    company=(row.get("Company") or "").strip(); title=(row.get("Title") or "").strip()
    p=parse_notes(row.get("Notes")); st=(row.get("Status") or "").strip()
    slug=slugkey(company,title)
    url=(row.get("URL") or "").strip()
    k=url if url else f"nourl::{slug}::{seq}"
    rec={"key":k,"slug":slug,"company":company,"title":title,
         "role_slug":re.sub(r"[^a-z0-9]+","-",title.lower()).strip("-")[:60],
         "location":(row.get("Location") or "").strip(),"type":(row.get("Type") or "").strip(),
         "url":(row.get("URL") or "").strip(),"lane":(row.get("Lane") or "").strip(),
         "rec":(row.get("Rec") or "").strip(),"score":to_int(row.get("Score")),
         "status":st,"outcome":outcome(st),
         "strengths":(row.get("Strengths") or "").strip(),"gaps":(row.get("Gaps") or "").strip(),
         "comp_stated":p["comp_stated"],"verification":p["verification"],"cv_path":p["cv_path"],
         "folder_path":p["folder_path"],"jd_path":p["jd_path"],
         "date_added":norm_date(row.get("Date")),"notes_raw":str(row.get("Notes")) if row.get("Notes") else "",
         "cv_variant":classify_variant(title,row.get("Lane"),row.get("Strengths"),row.get("Gaps"))}
    # attach opportunity-folder inventory only for actively pursued rows (folder map is keyed by slug)
    rec.update(inventory(fmap.get(slug,"")) if rec["outcome"]=="active" else
               {"opp_folder":"","cv_file":"","has_jd":0,"cl_file":"","prep_count":0,"has_opp_folder":0})
    return rec

def _upsert(con, rec, now, run_id):
    last=con.execute("SELECT status FROM status_history WHERE key=? ORDER BY id DESC LIMIT 1",(rec["key"],)).fetchone()
    con.execute("""INSERT INTO opportunities
      (key,slug,company,title,role_slug,location,type,url,lane,rec,score,status,outcome,
       strengths,gaps,comp_stated,verification,cv_path,folder_path,jd_path,has_opp_folder,
       opp_folder,cv_file,has_jd,cl_file,prep_count,date_added,notes_raw,updated_at,cv_variant)
      VALUES
      (:key,:slug,:company,:title,:role_slug,:location,:type,:url,:lane,:rec,:score,:status,:outcome,
       :strengths,:gaps,:comp_stated,:verification,:cv_path,:folder_path,:jd_path,:has_opp_folder,
       :opp_folder,:cv_file,:has_jd,:cl_file,:prep_count,:date_added,:notes_raw,:updated_at,:cv_variant)
      ON CONFLICT(key) DO UPDATE SET
       slug=excluded.slug,company=excluded.company,title=excluded.title,role_slug=excluded.role_slug,location=excluded.location,
       type=excluded.type,url=excluded.url,lane=excluded.lane,rec=excluded.rec,score=excluded.score,
       status=excluded.status,outcome=excluded.outcome,strengths=excluded.strengths,gaps=excluded.gaps,
       comp_stated=excluded.comp_stated,verification=excluded.verification,cv_path=excluded.cv_path,
       folder_path=excluded.folder_path,jd_path=excluded.jd_path,has_opp_folder=excluded.has_opp_folder,
       opp_folder=excluded.opp_folder,cv_file=excluded.cv_file,has_jd=excluded.has_jd,cl_file=excluded.cl_file,
       prep_count=excluded.prep_count,date_added=excluded.date_added,notes_raw=excluded.notes_raw,updated_at=excluded.updated_at,
       cv_variant=excluded.cv_variant""",
      {**rec,"updated_at":now})
    if not last or last[0]!=rec["status"]:
        con.execute("INSERT INTO status_history(key,company,title,status,score,snapshot_date,run_id) VALUES(?,?,?,?,?,?,?)",
                    (rec["key"],rec["company"],rec["title"],rec["status"],rec["score"],now[:10],run_id))
        return 1
    return 0

def _new_run(con, op):
    con.execute("INSERT INTO runs(run_at,op,total,active,dead,new_transitions) VALUES(?,?,0,0,0,0)",
                (datetime.datetime.now().isoformat(timespec="seconds"),op))
    return con.execute("SELECT last_insert_rowid()").fetchone()[0]
def _finish_run(con, run_id, transitions):
    tot=con.execute("SELECT count(*),sum(outcome='active'),sum(outcome='dead') FROM opportunities").fetchone()
    con.execute("UPDATE runs SET total=?,active=?,dead=?,new_transitions=? WHERE run_id=?",
                (tot[0],tot[1] or 0,tot[2] or 0,transitions,run_id))

# ---------- operations ----------
def op_import_xlsx(path=None) -> None:
    """xlsx -> DB. Rebuilds opportunities (preserving rowid order), keeps history/scores. Seed + manual-edit reconcile."""
    import openpyxl
    src=path or XLSX
    wb=openpyxl.load_workbook(src,data_only=True); ws=wb["Job Pipeline"]
    rows=list(ws.iter_rows(values_only=True)); hdr=[str(h) for h in rows[0]]
    if hdr[:len(COLS)]!=COLS: sys.exit(f"SCHEMA DRIFT in {src}: {hdr} != {COLS}")
    fmap=load_fmap(); con=connect(); now=datetime.datetime.now().isoformat(timespec="seconds")
    run_id=_new_run(con,"import-xlsx")
    con.execute("DELETE FROM opportunities")  # full re-mirror; history/scores untouched
    seen={}; seq=0
    for r in rows[1:]:
        if not any(r): continue
        row=dict(zip(COLS,r))
        if not (row.get("Company") or row.get("Title")): continue
        seq+=1
        rec=_record(row,fmap,seq)
        # dedupe by identity (URL, or slug+seq for no-URL). On a true duplicate URL,
        # keep the MOST-PROGRESSED status so an active row never loses to a stale 'Skipped'.
        prev=seen.get(rec["key"])
        if prev is None or status_rank(rec["status"])>status_rank(prev["status"]):
            if prev is not None:  # merge: carry forward the better notes/score if the loser had them
                rec["notes_raw"]=rec["notes_raw"] or prev["notes_raw"]
                if rec["score"] is None: rec["score"]=prev["score"]
            seen[rec["key"]]=rec
    trans=0
    for rec in seen.values():
        trans+=_upsert(con,rec,now,run_id)
    _finish_run(con,run_id,trans)
    commit_back(con)
    dropped=seq-len(seen)
    print(f"import-xlsx: {seq} source rows -> {len(seen)} opportunities ({dropped} same-URL duplicates merged, {trans} transitions logged)")

def op_append(rows) -> None:
    """rows: list of dicts with the 13 column names (new discovered postings)."""
    fmap=load_fmap(); con=connect(); now=datetime.datetime.now().isoformat(timespec="seconds")
    run_id=_new_run(con,"append"); added=0; trans=0
    for row in rows:
        url=(row.get("URL") or "").strip()
        if url and con.execute("SELECT 1 FROM opportunities WHERE url=?",(url,)).fetchone():
            continue  # dedupe by URL
        rec=_record(row,fmap); trans+=_upsert(con,rec,now,run_id); added+=1
    _finish_run(con,run_id,trans); commit_back(con)
    print(f"append: {added} new opportunities ({trans} transitions)")

def op_set_status(url, status, note=None, date=None) -> None:
    con=connect(); now=datetime.datetime.now().isoformat(timespec="seconds")
    row=con.execute("SELECT key,company,title,score,notes_raw FROM opportunities WHERE url=?",(url,)).fetchone()
    if not row: con.close(); sys.exit(f"No opportunity with URL {url}")
    key,company,title,score,notes=row
    run_id=_new_run(con,"set-status")
    notes2=notes
    if note: notes2=(notes+" | " if notes else "")+note
    con.execute("UPDATE opportunities SET status=?,outcome=?,notes_raw=?,updated_at=? WHERE key=?",
                (status,outcome(status),notes2,now,key))
    # Hold clock: start hold_since on entering Hold, clear it on leaving (drives 28d auto-expiry)
    con.execute("UPDATE opportunities SET hold_since=? WHERE key=?",
                (date or now[:10] if status=="Hold" else None, key))
    last=con.execute("SELECT status FROM status_history WHERE key=? ORDER BY id DESC LIMIT 1",(key,)).fetchone()
    trans=0
    if not last or last[0]!=status:
        con.execute("INSERT INTO status_history(key,company,title,status,score,snapshot_date,run_id) VALUES(?,?,?,?,?,?,?)",
                    (key,company,title,status,score,date or now[:10],run_id)); trans=1
    _finish_run(con,run_id,trans); commit_back(con)
    print(f"set-status: {company} -> {status} ({'logged' if trans else 'no change'})")

def op_bulk_status(updates) -> int:
    """updates: list of {url, status, note?, date?}. One transaction for the whole batch."""
    con=connect(); now=datetime.datetime.now().isoformat(timespec="seconds")
    run_id=_new_run(con,"bulk-status"); changed=0; trans=0
    for u in updates:
        row=con.execute("SELECT key,company,title,score,notes_raw FROM opportunities WHERE url=?",(u["url"],)).fetchone()
        if not row: continue
        key,company,title,score,notes=row; status=u["status"]
        notes2=((notes+" | " if notes else "")+u["note"]) if u.get("note") else notes
        con.execute("UPDATE opportunities SET status=?,outcome=?,notes_raw=?,updated_at=? WHERE key=?",
                    (status,outcome(status),notes2,now,key)); changed+=1
        con.execute("UPDATE opportunities SET hold_since=? WHERE key=?",
                    (u.get("date") or now[:10] if status=="Hold" else None, key))
        last=con.execute("SELECT status FROM status_history WHERE key=? ORDER BY id DESC LIMIT 1",(key,)).fetchone()
        if not last or last[0]!=status:
            con.execute("INSERT INTO status_history(key,company,title,status,score,snapshot_date,run_id) VALUES(?,?,?,?,?,?,?)",
                        (key,company,title,status,score,u.get("date") or now[:10],run_id)); trans+=1
    _finish_run(con,run_id,trans); commit_back(con)
    print(f"bulk-status: {changed} rows updated ({trans} transitions)")
    return changed

def op_set_variant(url, variant) -> int:
    """Manually set the CV archetype for one opportunity (overrides the auto-classifier)."""
    if variant not in CV_VARIANTS:
        raise ValueError("Unknown CV variant")
    con=connect()
    n=con.execute("UPDATE opportunities SET cv_variant=?,cv_variant_manual=1,updated_at=? WHERE url=?",
                  (variant, datetime.datetime.now().isoformat(timespec="seconds"), url)).rowcount
    commit_back(con)
    print(f"set-variant: {url} -> {variant} ({'ok' if n else 'no match'})")
    return n

def op_seed_scores() -> None:
    """Fold scores.json (one-time) into the scores table."""
    p=os.path.join(ROOT,"Automation","scores.json")
    if not os.path.exists(p): print("scores.json absent, skipping"); return
    d=json.load(open(p)); con=connect(); n=0
    for url,v in d.items():
        if not isinstance(v,dict) or "frac" not in v: continue
        f=v.get("frac",{})
        con.execute("INSERT OR REPLACE INTO scores VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (url,v.get("company"),v.get("role"),v.get("lane"),v.get("rec"),v.get("status"),
             v.get("orig_score"),f.get("title"),f.get("seniority"),f.get("geography"),
             f.get("comp"),f.get("skills"),f.get("sector"))); n+=1
    commit_back(con); print(f"seed-scores: {n} rubric breakdowns folded into scores table")

# ---------- disposition loop (Phase 3: pull-based WIP limits) ----------
def op_dispose(floor=50) -> int:
    """Forward junk-guard: auto-Skip undispositioned APPLY/CONSIDER rows scoring BELOW floor.
    Conservative by design (default 50, under the live CONSIDER score floor), so it never skips
    a legitimately-scored candidate; it only catches scorer misfires. Every skip is logged in
    status_history with a reason note and is fully reversible via set-status."""
    con=connect(); now=datetime.datetime.now().isoformat(timespec="seconds"); today=datetime.date.today().isoformat()
    rows=con.execute("""SELECT key,company,title,score,notes_raw FROM opportunities
        WHERE (status IS NULL OR status='') AND rec IN ('APPLY','CONSIDER','APPLY (overridden)')
          AND score IS NOT NULL AND score < ?""",(floor,)).fetchall()
    if not rows:
        con.close(); print(f"dispose: 0 rows below floor {floor} (no-op)"); return 0
    run_id=_new_run(con,"dispose")
    for key,company,title,score,notes in rows:
        note=(notes+" | " if notes else "")+f"auto-skip: below-floor {floor} ({today})"
        con.execute("UPDATE opportunities SET status='Skipped',outcome=?,notes_raw=?,updated_at=? WHERE key=?",
                    (outcome('Skipped'),note,now,key))
        con.execute("INSERT INTO status_history(key,company,title,status,score,snapshot_date,run_id) VALUES(?,?,?,?,?,?,?)",
                    (key,company,title,'Skipped',score,now[:10],run_id))
    _finish_run(con,run_id,len(rows)); commit_back(con)
    print(f"dispose: {len(rows)} auto-skipped below floor {floor}")
    return len(rows)

def op_batch(n=10) -> int:
    """Pull queue: surface the top N unsurfaced undispositioned rows for today's decisions.
    Idempotent within a day (only marks rows not already surfaced). Bounds the human decision
    load so discovery cannot flood disposition. surfaced_at is managed only here (never by upsert)."""
    con=connect(); today=datetime.date.today().isoformat()
    rows=con.execute("""SELECT key FROM opportunities
        WHERE (status IS NULL OR status='') AND rec IN ('APPLY','CONSIDER','APPLY (overridden)')
          AND (surfaced_at IS NULL OR surfaced_at='')
        ORDER BY score DESC LIMIT ?""",(n,)).fetchall()
    for (key,) in rows:
        con.execute("UPDATE opportunities SET surfaced_at=? WHERE key=?",(today,key))
    commit_back(con)
    print(f"batch: surfaced {len(rows)} row(s) for {today}")
    return len(rows)

def op_hold_expire(days=28) -> int:
    """Backstop so Hold never becomes a silent slow-Skip: move Hold rows older than `days`
    (by hold_since, falling back to the last status_history date) to Skipped. Logged + reversible."""
    con=connect(); now=datetime.datetime.now().isoformat(timespec="seconds"); today=datetime.date.today()
    lastmove={k:d for k,d in con.execute("SELECT key, MAX(snapshot_date) FROM status_history GROUP BY key").fetchall()}
    rows=con.execute("SELECT key,company,title,score,hold_since,date_added,notes_raw FROM opportunities WHERE status='Hold'").fetchall()
    run_id=None; expired=0
    for key,company,title,score,hold_since,da,notes in rows:
        ref=hold_since or lastmove.get(key) or da
        try: age=(today - datetime.date.fromisoformat(str(ref)[:10])).days
        except Exception: age=None
        if age is None or age<days: continue
        if run_id is None: run_id=_new_run(con,"hold-expire")
        note=(notes+" | " if notes else "")+f"auto-skip: hold-expired >{days}d ({today.isoformat()})"
        con.execute("UPDATE opportunities SET status='Skipped',outcome=?,hold_since=NULL,notes_raw=?,updated_at=? WHERE key=?",
                    (outcome('Skipped'),note,now,key))
        con.execute("INSERT INTO status_history(key,company,title,status,score,snapshot_date,run_id) VALUES(?,?,?,?,?,?,?)",
                    (key,company,title,'Skipped',score,now[:10],run_id))
        expired+=1
    if run_id is not None: _finish_run(con,run_id,expired)
    commit_back(con); print(f"hold-expire: {expired} Hold row(s) older than {days}d auto-skipped")
    return expired

# ---------- exports (DB -> views) ----------
def aggregate(recs) -> dict[str, Any]:
    from collections import Counter
    def cnt(k): return dict(Counter(r[k] or "(blank)" for r in recs).most_common())
    scored=[r["score"] for r in recs if r["score"] is not None]
    bk={"<60":0,"60-74":0,"75-84":0,"85+":0}
    for s in scored: bk["<60" if s<60 else "60-74" if s<75 else "75-84" if s<85 else "85+"]+=1
    lanes={}
    for r in recs:
        L=r["lane"] or "(blank)"; lanes.setdefault(L,[])
        if r["score"] is not None: lanes[L].append(r["score"])
    def country(loc):
        l=(loc or "").lower()
        if "remote" in l: return "Remote"
        # Extend this list to your own target regions.
        for k,c in [("mexico","Mexico"),("spain","Spain"),("united states","US"),
                    ("usa","US"),("brazil","Brazil"),("argentina","Argentina")]:
            if k in l: return c
        return "Other/Unknown"
    return {"by_status":cnt("status"),"by_lane":cnt("lane"),"by_rec":cnt("rec"),"by_outcome":cnt("outcome"),
            "by_country":dict(Counter(country(r["location"]) for r in recs).most_common()),
            "score_buckets":bk,"avg_score_by_lane":{k:(round(sum(v)/len(v),1) if v else None) for k,v in lanes.items()},
            "avg_score_overall":round(sum(scored)/len(scored),1) if scored else None,
            "funnel":{"discovered":len(recs),
                      "considered":sum(r["rec"] in ("CONSIDER","APPLY","APPLY (overridden)") for r in recs),
                      "applied_or_beyond":sum(r["outcome"]=="active" for r in recs),
                      "in_interview":sum(r["status"] in ("Phone Screen","Technical","Onsite") for r in recs)}}

def read_recs(con) -> list[dict[str, Any]]:
    cols=[c[1] for c in con.execute("PRAGMA table_info(opportunities)")]
    return [dict(zip(cols,row)) for row in con.execute("SELECT * FROM opportunities ORDER BY rowid")]

def build_payload(con) -> dict[str, Any]:
    recs=read_recs(con)
    return {"generated":datetime.datetime.now().isoformat(timespec="seconds"),
            "source":"pipeline.sqlite (DB-primary; xlsx is a derived view)","count":len(recs),
            "opportunities":sorted(recs,key=lambda r:-(r["score"] or 0)),"aggregates":aggregate(recs),
            "history":[dict(zip(["key","company","title","status","score","snapshot_date","run_id"],row))
                       for row in con.execute("SELECT key,company,title,status,score,snapshot_date,run_id FROM status_history ORDER BY id")],
            "runs":[dict(zip(["run_id","run_at","op","total","active","dead","new_transitions"],row))
                    for row in con.execute("SELECT run_id,run_at,op,total,active,dead,new_transitions FROM runs ORDER BY run_id")]}

def op_export() -> None:
    import openpyxl
    from openpyxl.styles import PatternFill, Font
    from openpyxl.utils import get_column_letter
    con=connect()
    recs=read_recs(con)
    # ---- derived xlsx (human read-only view) ----
    wb=openpyxl.Workbook(); ws=wb.active
    assert ws is not None  # a new Workbook always has its first sheet
    ws.title="Job Pipeline"
    ws.append(COLS)
    for c in ws[1]: c.font=Font(bold=True)
    def fill(hexc): return PatternFill("solid", fgColor=hexc)
    for r in recs:
        ws.append([r["score"],r["rec"],r["title"],r["company"],r["location"],r["type"],r["url"],
                   r["strengths"],r["gaps"],r["status"],r["notes_raw"],r["date_added"],r["lane"]])
        row=ws[ws.max_row]
        s=r["score"]
        if s is not None:
            row[0].fill=fill("C6EFCE" if s>=75 else "FFEB9C" if s>=60 else "FFC7CE")
        if r["status"] in STATUS_FILL: row[9].fill=fill(STATUS_FILL[r["status"]])
    ws.freeze_panes="A2"
    for i,w in enumerate([7,11,40,20,22,9,16,40,30,16,50,12,10],1):
        ws.column_dimensions[get_column_letter(i)].width=w
    # banner sheet so a human knows it is derived
    note=wb.create_sheet("READ_ME"); note["A1"]="DERIVED VIEW — generated from data/pipeline.sqlite."
    note["A2"]="Do NOT hand-edit. Source of truth is the database. To capture an edit: pipeline_db.py import-xlsx"
    note["A3"]="Regenerate: python3 -m tooling.pipeline_db export"
    sheet=io.BytesIO(); wb.save(sheet)
    state_file.write_bytes(XLSX,sheet.getvalue())
    # ---- pipeline_data.js (artifacts) ----
    payload=build_payload(con)
    state_file.write(JS,"// Auto-generated by pipeline_db.py export — do not edit.\nwindow.PIPELINE_DB = "
                     +json.dumps(payload,ensure_ascii=False)+";\n")
    con.close()
    a=payload["aggregates"]
    print(f"export: {len(recs)} rows -> {XLSX} (derived view) + {JS}")
    print(f"        funnel={a['funnel']} avg_score={a['avg_score_overall']}")

def op_query(sql) -> None:
    con=connect()
    try:
        for row in con.execute(sql).fetchall(): print(row)
    finally: con.close()

# ---------- persistence heartbeat (Phase 1) ----------
def op_dump() -> str:
    """Write a deterministic SQL text dump of the DB. This is the CANONICAL, diffable,
    human-readable backup (the binary pipeline.sqlite is snapshot-only). Restore with:
    sqlite3 data/pipeline.sqlite < data/pipeline.sql"""
    con=connect()
    lines=[line+"\n" for line in con.iterdump()]
    con.close()
    state_file.write(SQL_DUMP,"".join(lines))
    n=len(lines)
    print(f"dump: {SQL_DUMP} ({n} lines)")
    return SQL_DUMP

def _git(*args):
    import subprocess
    return subprocess.run(["git","-C",ROOT,*args],capture_output=True,text=True)

def op_commit(message=None) -> int:
    """Stage the content allowlist (explicit paths, never -A) and commit if there is a delta."""
    if _git("rev-parse","--is-inside-work-tree").returncode!=0:
        print("commit: not a git repo, skipping"); return 0
    _git("add","--",*COMMIT_ALLOWLIST)
    staged=_git("diff","--cached","--name-only").stdout.strip()
    if not staged:
        print("commit: nothing to commit"); return 0
    msg=message or f"heartbeat: pipeline sync {datetime.datetime.now().isoformat(timespec='minutes')}"
    c=_git("commit","-m",msg)
    if c.returncode!=0:
        print(f"commit: FAILED\n{c.stderr.strip()}"); return 0
    print(f"commit: {len(staged.splitlines())} paths committed ({msg})")
    return len(staged.splitlines())

def op_snapshot(push=False) -> None:
    """Off-disk durability. `--push` pushes to the git remote (the real off-disk copy).
    A local binary snapshot dir can be set via PIPELINE_SNAPSHOT_DIR (pruned to last 14);
    note the house automation rule discourages iCloud paths, so git remote is preferred."""
    out=[]
    snapdir=os.environ.get("PIPELINE_SNAPSHOT_DIR")
    if snapdir:
        os.makedirs(snapdir,exist_ok=True)
        stamp=datetime.datetime.now().strftime("%Y%m%dT%H%M%S")
        dst=os.path.join(snapdir,f"pipeline_{stamp}.sqlite")
        shutil.copyfile(DB,dst)
        snaps=sorted(f for f in os.listdir(snapdir) if f.startswith("pipeline_") and f.endswith(".sqlite"))
        for old in snaps[:-14]: os.remove(os.path.join(snapdir,old))
        out.append(f"local snapshot {dst}")
    if push:
        if _git("remote").stdout.strip():
            p=_git("push")
            out.append("pushed" if p.returncode==0 else f"push FAILED: {p.stderr.strip()}")
        else:
            out.append("no git remote configured, skip push")
    print("snapshot: "+("; ".join(out) if out else "nothing to do (set PIPELINE_SNAPSHOT_DIR or pass --push)"))

def op_stamp(task_id) -> int:
    """Write last_run (UTC ISO) for a scheduled task into jh_tasks.json. Self-stamping removes
    the manual 'actualiza el monitor' nudge: each skill stamps itself on completion."""
    if not os.path.exists(JH_TASKS): print(f"stamp: {JH_TASKS} absent"); return 0
    # Strict, not read_for_write: a stamp cannot start a fresh task list, so a damaged one stays where it is.
    try: data=state_file.read(JH_TASKS,{})
    except state_file.Unreadable as e: print(f"stamp: {e}"); return 0
    now=datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ")
    if not any(t.get("id")==task_id for t in data.get("tasks",[])):
        print(f"stamp: no task '{task_id}' in jh_tasks.json"); return 0
    for t in data["tasks"]:
        if t.get("id")==task_id: t["last_run"]=now
    data["captured"]=datetime.date.today().isoformat()
    state_file.write(JH_TASKS,json.dumps(data,indent=2,ensure_ascii=False))
    print(f"stamp: {task_id} last_run={now}")
    return 1

def op_persist(message=None, push=False) -> None:
    """One-line heartbeat for skill tails: dump -> commit -> optional push."""
    op_dump(); op_commit(message); op_snapshot(push=push)

# ---------- CLI ----------
def main() -> None:
    ap=argparse.ArgumentParser(); sub=ap.add_subparsers(dest="cmd",required=True)
    sub.add_parser("export")
    ix=sub.add_parser("import-xlsx"); ix.add_argument("path",nargs="?")
    sub.add_parser("seed-scores")
    ap_a=sub.add_parser("append"); ap_a.add_argument("--json",required=True,help="path to a JSON row or list of rows")
    ss=sub.add_parser("set-status"); ss.add_argument("--url",required=True); ss.add_argument("--status",required=True)
    ss.add_argument("--note"); ss.add_argument("--date")
    sv=sub.add_parser("set-variant"); sv.add_argument("--url",required=True); sv.add_argument("--variant",required=True)
    q=sub.add_parser("query"); q.add_argument("sql")
    sub.add_parser("dump")
    cm=sub.add_parser("commit"); cm.add_argument("--message")
    sn=sub.add_parser("snapshot"); sn.add_argument("--push",action="store_true")
    stp=sub.add_parser("stamp"); stp.add_argument("--task",required=True)
    pe=sub.add_parser("persist"); pe.add_argument("--message"); pe.add_argument("--push",action="store_true")
    dp=sub.add_parser("dispose"); dp.add_argument("--floor",type=int,default=50)
    bt=sub.add_parser("batch"); bt.add_argument("--n",type=int,default=10)
    he=sub.add_parser("hold-expire"); he.add_argument("--days",type=int,default=28)
    a=ap.parse_args()
    if a.cmd=="export": op_export()
    elif a.cmd=="import-xlsx": op_import_xlsx(a.path)
    elif a.cmd=="seed-scores": op_seed_scores()
    elif a.cmd=="append":
        data=json.load(open(a.json)); op_append(data if isinstance(data,list) else [data])
    elif a.cmd=="set-status": op_set_status(a.url,a.status,a.note,a.date)
    elif a.cmd=="set-variant": op_set_variant(a.url,a.variant)
    elif a.cmd=="query": op_query(a.sql)
    elif a.cmd=="dump": op_dump()
    elif a.cmd=="commit": op_commit(a.message)
    elif a.cmd=="snapshot": op_snapshot(a.push)
    elif a.cmd=="stamp": op_stamp(a.task)
    elif a.cmd=="persist": op_persist(a.message, a.push)
    elif a.cmd=="dispose": op_dispose(a.floor)
    elif a.cmd=="batch": op_batch(a.n)
    elif a.cmd=="hold-expire": op_hold_expire(a.days)

if __name__=="__main__": main()
