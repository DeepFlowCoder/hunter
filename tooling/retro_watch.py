#!/usr/bin/env python3
"""
retro_watch.py — find interview transcripts that have no evaluation yet.

Feeds the backward learning loop. A daily monitor calls this and
auto-fires a retro on 'ready' transcripts (>= MIN_WORDS), and alerts on 'short'
ones instead of writing a junk evaluation. `retro_lag` (count of ready) is the health
metric that says how far behind the learning loop is (target 0).

Matching: app receipts require exact transcript path + content hash. Legacy
evaluations match normalized-company + date.
  transcript  recordings/{Company}/{YYYY-MM-DD}_{round}.txt   (or legacy flat file)
  evaluation  data/evaluations/{Company}_{YYYY-MM-DD}[_{round}]_retro.md
Undated files (no YYYY-MM-DD in the name) and obvious non-transcripts (narration scripts)
are bucketed separately for manual review, never auto-fired.

Privacy: recordings/ and data/evaluations/ are private + gitignored. This
reads filenames, word counts and content hashes; it never copies transcript text anywhere.

CLI:
  python3 tooling/retro_watch.py         # human summary
  python3 tooling/retro_watch.py json    # machine-readable for automation
"""
import os, re, glob, json, sys, hashlib

ROOT = os.environ.get("PIPELINE_ROOT") or os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
REC  = os.environ.get("RECORDINGS_DIR") or os.path.join(ROOT, "recordings")
EVAL = os.environ.get("EVALUATIONS_DIR") or os.path.join(ROOT, "data", "evaluations")
MIN_WORDS = int(os.environ.get("RETRO_MIN_WORDS", "300"))
DATE = re.compile(r"(\d{4}-\d{2}-\d{2})")
SKIP_NAME = re.compile(r"narration|_script|study[_ ]?aid", re.I)

def norm(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())

def eval_index():
    """Map date -> set of normalized company names already evaluated on that date."""
    idx = {}
    for p in glob.glob(os.path.join(EVAL, "*_retro.md")):
        with open(p, encoding="utf-8") as stream:
            if stream.readline().strip() == "<!-- role-recording-receipt -->":
                continue  # newer receipts match exact transcript and content below
        base = os.path.basename(p)[:-len("_retro.md")]
        m = DATE.search(base)
        if not m:
            continue
        idx.setdefault(m.group(1), set()).add(norm(base[:m.start()]))
    return idx

def is_evaluated(company_norm, date, idx):
    """Matched when date agrees AND either company name is a prefix of the other,
    so 'Stripe Support PM' (folder) matches an eval keyed on 'Stripe'."""
    for ec in idx.get(date, ()):
        if company_norm and ec and (company_norm.startswith(ec) or ec.startswith(company_norm)):
            return True
    return False

def company_of(path):
    rel = os.path.relpath(path, REC)
    parts = rel.split(os.sep)
    return parts[0] if len(parts) > 1 else os.path.splitext(parts[0])[0]

def word_count(path):
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            return sum(len(line.split()) for line in f)
    except OSError:
        return 0

def scan():
    idx = eval_index()
    exact = {}
    for receipt in glob.glob(os.path.join(EVAL, "*_retro.json")):
        try:
            with open(receipt, encoding="utf-8") as stream:
                value = json.load(stream)
            exact[value["transcript"]] = value["sha256"]
        except (OSError, ValueError, KeyError):
            continue
    ready, short, undated = [], [], []
    for p in glob.glob(os.path.join(REC, "**", "*.txt"), recursive=True):
        base = os.path.basename(p)
        if SKIP_NAME.search(base):
            continue
        company = company_of(p)
        rec = {"path": os.path.relpath(p, ROOT), "company": company, "words": word_count(p)}
        m = DATE.search(base)
        if not m:
            undated.append(rec); continue
        rec["date"] = m.group(1)
        relative = os.path.relpath(p, REC)
        generated = bool(re.search(r"_[a-f0-9]{12}\.txt$", base))
        if relative in exact:
            with open(p, "rb") as stream:
                if hashlib.sha256(stream.read()).hexdigest() == exact[relative]:
                    continue
        if not generated and relative not in exact and is_evaluated(norm(company), rec["date"], idx):
            continue  # already evaluated -> skip
        (ready if rec["words"] >= MIN_WORDS else short).append(rec)
    ready.sort(key=lambda x: x.get("date", ""))
    return {"ready": ready, "short": short, "undated": undated,
            "retro_lag": len(ready), "min_words": MIN_WORDS}

def main():
    r = scan()
    if len(sys.argv) > 1 and sys.argv[1] == "json":
        print(json.dumps(r, ensure_ascii=False, indent=2)); return
    print(f"retro_watch: {r['retro_lag']} ready for retro, {len(r['short'])} too short, {len(r['undated'])} undated (min_words={r['min_words']})")
    for x in r["ready"]:   print(f"  READY   {x['company']:22} {x.get('date',''):11} {x['words']:>5}w  {x['path']}")
    for x in r["short"]:   print(f"  SHORT   {x['company']:22} {x.get('date',''):11} {x['words']:>5}w  {x['path']}")
    for x in r["undated"]: print(f"  UNDATED {x['company']:22} {'':11} {x['words']:>5}w  {x['path']}")

if __name__ == "__main__":
    main()
